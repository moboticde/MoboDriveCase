// Arduino Due + INA226 voltage/current sampler.
// Measurement cadence and conversion logic match MoboDriveElectronic.
// Due I2C: SDA=20, SCL=21. Serial uses the Programming Port.

#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include "INA226.h"

#define BIN Serial
#define DEBUG_TEXT_OUTPUT 1

static const uint8_t INA_ADDR = 0x40;
static const uint16_t SAMPLE_PERIOD_MS = 10;
static const uint16_t DEBUG_PRINT_PERIOD_MS = 500;
static const uint8_t INA226_REG_CONFIG = 0x00;

// INA226 closest match to MoboDriveElectronic's INA237 setup:
// AVG=1024, VBUSCT=140 us, VSHCT=332 us, MODE=shunt+bus continuous.
// INA237 uses AVG=1024, bus=150 us, current/shunt=280 us.
static const uint16_t INA226_CONFIG_FAST_AVG = 0x4E17;

INA226 INA(INA_ADDR);

// ===== PROTOCOL =====
static const uint8_t H0 = 0xAA, H1 = 0x55;
static const uint8_t CMD_GET_STATE          = 0x01, RSP_STATE            = 0x81;
static const uint8_t CMD_GET_RELAYS         = 0x02, RSP_RELAYS           = 0x82;
static const uint8_t CMD_GET_MEAS           = 0x03, RSP_MEAS             = 0x83;
static const uint8_t CMD_GET_MEAS_N         = 0x04, RSP_MEAS_N           = 0x84;
static const uint8_t CMD_GET_VOLTAGE        = 0x05, RSP_VOLTAGE          = 0x85;
static const uint8_t CMD_GET_CURRENT        = 0x06, RSP_CURRENT          = 0x86;
static const uint8_t CMD_GET_RESISTANCE     = 0x07, RSP_RESISTANCE       = 0x87;
static const uint8_t CMD_GET_POWER          = 0x08, RSP_POWER            = 0x88;
static const uint8_t CMD_GET_ACTIVE_SENSOR  = 0x09, RSP_ACTIVE_SENSOR    = 0x89;
static const uint8_t CMD_SET_RELAYS_MASK    = 0x11, RSP_SET_RELAYS_MASK  = 0x91;
static const uint8_t CMD_SET_ACTIVE_SENSOR  = 0x12, RSP_SET_ACTIVE_SENSOR= 0x92;
static const uint8_t CMD_PAUSE              = 0x13, RSP_PAUSE            = 0x93;
static const uint8_t CMD_RESUME             = 0x14, RSP_RESUME           = 0x94;

// Keep the same electrical calibration already used in this test sketch.
static const float SHUNT_OHMS = 0.002f;
static const float CURRENT_LSB_mA = 0.10f;
static const float CURRENT_ZERO_mA = 0.0f;
static const uint16_t BUS_V_SCALING_E4 = 10000;

static int32_t g_V_mV = -1;
static int32_t g_I_mA = 0;
static int32_t g_R_mOhm = 0;
static int32_t g_P_mW = 0;
static uint32_t g_sample_ms = 0;
static uint32_t g_sample_seq = 0;
static bool g_ina_ok = false;
static uint16_t g_relay_bits = 0;

static inline void le16(uint8_t *p, uint16_t v){ p[0]=uint8_t(v); p[1]=uint8_t(v>>8); }
static inline void le32(uint8_t *p, int32_t  v){ p[0]=uint8_t(v); p[1]=uint8_t(v>>8); p[2]=uint8_t(v>>16); p[3]=uint8_t(v>>24); }

struct FrameWriter {
  uint8_t typ; uint16_t len; uint8_t csum;
  void begin(uint8_t t, uint16_t l) {
    typ = t; len = l;
    BIN.write(H0); BIN.write(H1);
    BIN.write(typ);
    BIN.write((uint8_t)(len & 0xFF));
    BIN.write((uint8_t)(len >> 8));
    csum = typ + (uint8_t)(len & 0xFF) + (uint8_t)(len >> 8);
  }
  void write(const uint8_t* buf, uint16_t n){
    BIN.write(buf, n);
    for (uint16_t i=0;i<n;i++) csum = (uint8_t)(csum + buf[i]);
  }
  void writeByte(uint8_t b){ BIN.write(b); csum = (uint8_t)(csum + b); }
  void end(){ BIN.write(csum); }
};

static inline void rsp_i32(uint8_t resp_type, int32_t val){
  uint8_t pl[4]; le32(pl, val);
  FrameWriter fw; fw.begin(resp_type, 4); fw.write(pl, 4); fw.end();
}

static inline void snapshot(int32_t &I_mA, int32_t &V_mV, int32_t &R_mOhm,
                            int32_t &P_mW, uint32_t &t_ms, uint32_t &seq) {
  noInterrupts();
  I_mA = g_I_mA; V_mV = g_V_mV; R_mOhm = g_R_mOhm; P_mW = g_P_mW;
  t_ms = g_sample_ms; seq = g_sample_seq;
  interrupts();
}

static bool writeInaRegister16(uint8_t reg, uint16_t value) {
  Wire.beginTransmission(INA_ADDR);
  Wire.write(reg);
  Wire.write((uint8_t)(value >> 8));
  Wire.write((uint8_t)(value & 0xFF));
  return Wire.endTransmission() == 0;
}

static bool setFastModeIfAvailable() {
  return writeInaRegister16(INA226_REG_CONFIG, INA226_CONFIG_FAST_AVG);
}

static bool init_ina() {
  Wire.begin();           // Due: SDA=20, SCL=21
  delay(5);

  if (!INA.begin()) return false;

  if (INA.configure(SHUNT_OHMS, CURRENT_LSB_mA, CURRENT_ZERO_mA, BUS_V_SCALING_E4)) {
    return false;
  }

  return setFastModeIfAvailable();
}

// Same sampler shape as MoboDriveElectronic:
// read V and I, accept only non-NaN values, round V to mV, compute R/P.
static void sample_task() {
  static uint32_t next_due = 0;
  const uint32_t now = millis();
  if ((int32_t)(now - next_due) < 0) return;
  next_due = now + SAMPLE_PERIOD_MS;

  if (!g_ina_ok) return;

  int32_t V_mV = -1;
  int32_t I_mA = 0;
  int32_t R_mOhm = 0;
  int32_t P_mW = 0;

  float v = INA.getBusVoltage();   // Volts, equivalent role to getBusVoltage_V()
  float c = INA.getCurrent_mA();   // mA

  if (!isnan(v) && !isnan(c)) {
    V_mV = (int32_t)lrintf(v * 1000.0f);
    I_mA = (int32_t)lrintf(c);
  }

  if (V_mV >= 0) {
    if (I_mA != 0) {
      int64_t tmp = ((int64_t)V_mV * 1000) / (int64_t)I_mA; // mOhm
      if (tmp > INT32_MAX) tmp = INT32_MAX;
      if (tmp < INT32_MIN) tmp = INT32_MIN;
      R_mOhm = (int32_t)tmp;
    } else {
      R_mOhm = 0;
    }

    int64_t mw = ((int64_t)V_mV * (int64_t)I_mA) / 1000; // mW
    if (mw > INT32_MAX) mw = INT32_MAX;
    if (mw < INT32_MIN) mw = INT32_MIN;
    P_mW = (int32_t)mw;
  } else {
    R_mOhm = 0;
    P_mW = 0;
  }

  g_V_mV = V_mV;
  g_I_mA = I_mA;
  g_R_mOhm = R_mOhm;
  g_P_mW = P_mW;
  g_sample_ms = now;
  g_sample_seq++;
}

// ===== RESPONSES =====
static void rsp_state() {
  int32_t I,V,R,P; uint32_t t,seq;
  snapshot(I,V,R,P,t,seq);
  uint8_t flags = g_ina_ok ? 0x01 : 0x00;
  if (V >= 0) flags |= 0x02;

  uint8_t pl[15];
  le16(pl+0, g_relay_bits);
  le32(pl+2, R);
  le32(pl+6, I);
  le32(pl+10, V);
  pl[14] = flags;

  FrameWriter fw; fw.begin(RSP_STATE, sizeof(pl)); fw.write(pl, sizeof(pl)); fw.end();
}

static void rsp_relays() {
  uint8_t pl[2]; le16(pl, g_relay_bits);
  FrameWriter fw; fw.begin(RSP_RELAYS, sizeof(pl)); fw.write(pl, sizeof(pl)); fw.end();
}

static void rsp_meas_single() {
  int32_t I,V,R,P; uint32_t t,seq;
  snapshot(I,V,R,P,t,seq);
  uint8_t pl[12]; le32(pl+0, I); le32(pl+4, V); le32(pl+8, R);
  FrameWriter fw; fw.begin(RSP_MEAS, sizeof(pl)); fw.write(pl, sizeof(pl)); fw.end();
}

static void rsp_meas_n(uint16_t N) {
  const uint16_t sample_bytes = 12;
  const uint16_t total = (uint16_t)(N * sample_bytes);
  FrameWriter fw; fw.begin(RSP_MEAS_N, total);

  uint8_t buf[12];
  uint32_t last_seq; noInterrupts(); last_seq = g_sample_seq; interrupts();

  for (uint16_t i=0; i<N; ++i) {
    while (true) {
      sample_task();
      uint32_t seq; noInterrupts(); seq = g_sample_seq; interrupts();
      if (seq != last_seq) { last_seq = seq; break; }
      delayMicroseconds(200);
    }

    int32_t I,V,R,P; uint32_t t,seq;
    snapshot(I,V,R,P,t,seq);
    le32(buf+0, I); le32(buf+4, V); le32(buf+8, R);
    fw.write(buf, sizeof(buf));
  }
  fw.end();
}

static void rsp_voltage()    { int32_t I,V,R,P; uint32_t t,seq; snapshot(I,V,R,P,t,seq); rsp_i32(RSP_VOLTAGE,    V); }
static void rsp_current()    { int32_t I,V,R,P; uint32_t t,seq; snapshot(I,V,R,P,t,seq); rsp_i32(RSP_CURRENT,    I); }
static void rsp_resistance() { int32_t I,V,R,P; uint32_t t,seq; snapshot(I,V,R,P,t,seq); rsp_i32(RSP_RESISTANCE, R); }
static void rsp_power()      { int32_t I,V,R,P; uint32_t t,seq; snapshot(I,V,R,P,t,seq); rsp_i32(RSP_POWER,      P); }

static void rsp_active_sensor() {
  uint8_t pl[1] = {0};
  FrameWriter fw; fw.begin(RSP_ACTIVE_SENSOR, 1); fw.write(pl, 1); fw.end();
}

static void set_active_sensor(uint8_t idx) {
  uint8_t pl[1] = {0};
  (void)idx;
  FrameWriter fw; fw.begin(RSP_SET_ACTIVE_SENSOR, 1); fw.write(pl, 1); fw.end();
}

// ===== RX PARSER =====
enum RxState : uint8_t { HUNT_AA=0, HUNT_55, GOT_TYPE, GOT_LEN_L, GOT_LEN_H, RECV_PAYLOAD, GOT_SUM };
static RxState  rx_state = HUNT_AA;
static uint8_t  rx_type  = 0;
static uint16_t rx_len   = 0;
static uint8_t  rx_sum   = 0;
static uint16_t rx_pos   = 0;
static uint8_t  rx_buf[16];

static inline void parser_reset(){ rx_state=HUNT_AA; rx_type=0; rx_len=0; rx_sum=0; rx_pos=0; }

static void process_cmd(uint8_t typ, const uint8_t* pl, uint16_t ln) {
  switch (typ) {
    case CMD_GET_STATE:         rsp_state(); return;
    case CMD_GET_RELAYS:        rsp_relays(); return;
    case CMD_GET_MEAS:          rsp_meas_single(); return;
    case CMD_GET_MEAS_N:        if (ln>=2){ uint16_t N = (uint16_t)pl[0] | ((uint16_t)pl[1] << 8); rsp_meas_n(N); } return;
    case CMD_GET_VOLTAGE:       rsp_voltage(); return;
    case CMD_GET_CURRENT:       rsp_current(); return;
    case CMD_GET_RESISTANCE:    rsp_resistance(); return;
    case CMD_GET_POWER:         rsp_power(); return;
    case CMD_GET_ACTIVE_SENSOR: rsp_active_sensor(); return;
    case CMD_SET_ACTIVE_SENSOR: if (ln>=1){ set_active_sensor(pl[0]); } return;
    case CMD_PAUSE:             { FrameWriter fw; fw.begin(RSP_PAUSE, 0); fw.end(); return; }
    case CMD_RESUME:            { FrameWriter fw; fw.begin(RSP_RESUME, 0); fw.end(); return; }
    case CMD_SET_RELAYS_MASK: {
      if (ln>=2){
        g_relay_bits = (uint16_t)pl[0] | ((uint16_t)pl[1] << 8);
        uint8_t ack[2]; le16(ack, g_relay_bits);
        FrameWriter fw; fw.begin(RSP_SET_RELAYS_MASK, 2); fw.write(ack, 2); fw.end();
      }
      return;
    }
    default: return;
  }
}

static void pump_serial() {
  while (BIN.available()) {
    uint8_t b = (uint8_t)BIN.read();
    switch (rx_state) {
      case HUNT_AA:   rx_state = (b==H0) ? HUNT_55 : HUNT_AA; break;
      case HUNT_55:   rx_state = (b==H1) ? GOT_TYPE : HUNT_AA; break;
      case GOT_TYPE:  rx_type = b; rx_state = GOT_LEN_L; break;
      case GOT_LEN_L: rx_len  = b; rx_state = GOT_LEN_H; break;
      case GOT_LEN_H:
        rx_len |= ((uint16_t)b << 8);
        if (rx_len > sizeof(rx_buf)) { parser_reset(); break; }
        rx_pos = 0;
        rx_state = (rx_len == 0) ? GOT_SUM : RECV_PAYLOAD;
        break;
      case RECV_PAYLOAD:
        rx_buf[rx_pos++] = b;
        if (rx_pos >= rx_len) rx_state = GOT_SUM;
        break;
      case GOT_SUM: {
        rx_sum = b;
        uint8_t want = (uint8_t)(rx_type + (uint8_t)(rx_len & 0xFF) + (uint8_t)(rx_len >> 8));
        for (uint16_t i=0;i<rx_len;i++) want = (uint8_t)(want + rx_buf[i]);
        if (want == rx_sum) process_cmd(rx_type, rx_buf, rx_len);
        parser_reset();
        break;
      }
    }
  }
}

static void debug_print_voltage() {
#if DEBUG_TEXT_OUTPUT
  static uint32_t next_due = 0;
  const uint32_t now = millis();
  if ((int32_t)(now - next_due) < 0) return;
  next_due = now + DEBUG_PRINT_PERIOD_MS;

  int32_t I,V,R,P; uint32_t t,seq;
  snapshot(I,V,R,P,t,seq);

  BIN.print("DEBUG voltage=");
  if (V < 0) {
    BIN.println("nan");
  } else {
    BIN.print(V / 1000.0f, 3);
    BIN.println(" V");
  }
#endif
}

void setup() {
  BIN.begin(115200);
  while (!BIN && millis() < 2000) {}

  Wire.begin();
  Wire.setClock(100000);

  g_ina_ok = init_ina();
  if (!g_ina_ok) {
    return;
  }
}

void loop() {
  pump_serial();
  sample_task();
  debug_print_voltage();
}
