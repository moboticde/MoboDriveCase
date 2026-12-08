// RelayAndINA_reqresp.ino — Arduino Due + 3x INA237 + 16x2 LCD (LiquidCrystal)
// I2C: SDA=20, SCL=21. INA237 @ 0x40, 0x41, 0x45. LCD on parallel (pins below).

#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include <Adafruit_INA237.h>
#include <LiquidCrystal.h>

// ===== FEATURES =====
#define BIN SerialUSB         // 1=SerialUSB (Due Native), 0=Serial (Programming)
static const uint16_t SAMPLE_PERIOD_MS = 10; // sampler cadence (~100 Hz)
static const uint8_t E_STOP = 34; 
const uint8_t  RESISTOR_SENSOR_PIN = A1;     // ADC input for divider (R_unknown to 3.3V, 1k to GND)
const float    VREF = 3.3f;                  // Due is 3.3V
const uint16_t ADC_MAX = 4095;               // 12-bit
const float    R_KNOWN_OHM = 1000.0f;        // 1k to GND

// ===== MULTI-INA CONFIG =====
#define INA_COUNT 3
static const uint8_t INA_ADDRS[INA_COUNT] = {0x40,0x41,0x45};
Adafruit_INA237 INA[INA_COUNT];

// ===== RELAYS (custom mapping, 13 channels) =====
static const uint8_t RELAY_COUNT = 13;
static const uint8_t relayPins[RELAY_COUNT] = {27,31,23,25,35,29,39,45,41,43,28,30,32};

// ===== LCD (20x4) =====
const int rs = 12, en = 11, d4 = 5, d5 = 4, d6 = 3, d7 = 2;
LiquidCrystal lcd(rs, en, d4, d5, d6, d7);

// --- E-STOP edge tracker ---
static bool e_stop_last = false;  // last stable state (false=not pressed)

// ---- Display mode ----
enum DisplayMode : uint8_t { MODE_NORMAL = 0, MODE_ESTOP = 1 };
static volatile DisplayMode g_display_mode = MODE_NORMAL;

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
// NEW: pause / resume to hold relays during host-side disconnects
static const uint8_t CMD_PAUSE              = 0x13, RSP_PAUSE            = 0x93;
static const uint8_t CMD_RESUME             = 0x14, RSP_RESUME           = 0x94;

// ===== GLOBAL STATE / CACHE =====
// g_flags: bit0=any INA present, bit1=active sensor has valid sample
volatile uint8_t  g_flags            = 0x00;
volatile uint16_t g_relay_bits       = 0;
volatile uint8_t  g_ina_ok_mask      = 0;       // bit i set => INA[i] OK
volatile uint8_t  g_active_idx       = 0;       // which INA is "active" for protocol
static volatile bool g_paused         = false;   // NEW: hold mode

// Per-sensor cached samples
volatile int32_t  g_V_mV[INA_COUNT]      = {-1,-1,-1};   // millivolts
volatile int32_t  g_I_mA[INA_COUNT]      = { 0, 0, 0 };  // milliamps
volatile int32_t  g_R_mOhm[INA_COUNT]    = { 0, 0, 0 };  // milliohms (from INA math; not used in responses now)
volatile int32_t  g_P_mW[INA_COUNT]      = { 0, 0, 0 };  // milliwatts
volatile uint32_t g_sample_ms[INA_COUNT] = { 0, 0, 0 };
volatile uint32_t g_sample_seq[INA_COUNT]= { 0, 0, 0 };
volatile uint32_t g_seq_global          = 0;    // increments on any new sample

// ===== NON-INIT (soft reset persistence) =====
// Attempt to preserve last relay bits & hold flag across soft resets.
// NOTE: Works if the .noinit section is not cleared by startup code. Power loss clears RAM.
__attribute__((section(".noinit"))) static uint32_t nv_magic;
__attribute__((section(".noinit"))) static uint16_t nv_relay_bits;
__attribute__((section(".noinit"))) static uint8_t  nv_hold;
#define NV_MAGIC 0xA55A5AA5
static inline void nv_store(uint16_t bits, bool hold) { nv_magic = NV_MAGIC; nv_relay_bits = bits; nv_hold = hold ? 1 : 0; }
static inline bool nv_load(uint16_t &bits, bool &hold) { if (nv_magic == NV_MAGIC) { bits = nv_relay_bits; hold = (nv_hold != 0); return true; } return false; }
static inline void nv_clear() { nv_magic = 0; }

// ===== UTIL =====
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

// ---- atomic snapshots ----
static inline void snapshot_idx(uint8_t idx, int32_t &I_mA, int32_t &V_mV, int32_t &R_mOhm,
                                int32_t &P_mW, uint32_t &t_ms, uint32_t &seq) {
  noInterrupts();
  I_mA = g_I_mA[idx]; V_mV = g_V_mV[idx]; R_mOhm = g_R_mOhm[idx]; P_mW = g_P_mW[idx];
  t_ms = g_sample_ms[idx]; seq = g_sample_seq[idx];
  interrupts();
}
static inline void snapshot_active(int32_t &I_mA, int32_t &V_mV, int32_t &R_mOhm,
                                   int32_t &P_mW, uint32_t &t_ms, uint32_t &seq) {
  uint8_t idx; noInterrupts(); idx = g_active_idx; interrupts();
  snapshot_idx(idx, I_mA, V_mV, R_mOhm, P_mW, t_ms, seq);
}

// ===== RESISTANCE (A1 divider) =====
static float measureResistanceOhm() {
  int raw = analogRead(RESISTOR_SENSOR_PIN);
  float v  = (float)raw * (VREF / (float)ADC_MAX);
  if (v < 0.001f) return INFINITY;                 // avoid divide-by-zero
  // Divider: 3.3V -- R_unknown -- node(A1) -- 1k -- GND
  // R_unknown = R_known * (Vref - Vnode) / Vnode
  return R_KNOWN_OHM * ((VREF - v) / v);
}
static int32_t measureResistance_mOhm() {
  float r = measureResistanceOhm();
  if (!isfinite(r) || r < 0) r = 0;
  long v = lroundf(r * 120.0f);     // scaling per your previous logic
  if (v > 2147483647L) v = 2147483647L;
  return (int32_t)v;
}

// ===== RELAYS =====
static void apply_relays(uint16_t mask) {
  for (uint8_t i=0; i<RELAY_COUNT; ++i)
    digitalWrite(relayPins[i], (mask & (1u << i)) ? HIGH : LOW);
}

// ===== INA CONFIG (optional tuning) =====
static void setFastModeIfAvailable(uint8_t i){
  INA[i].setShunt(0.008f, 20.0f);
  INA[i].setAveragingCount(INA2XX_COUNT_1024);
  INA[i].setVoltageConversionTime(INA2XX_TIME_150_us);
  INA[i].setCurrentConversionTime(INA2XX_TIME_280_us);
  INA[i].setTemperatureConversionTime(INA2XX_TIME_50_us);
}

// ===== INA INIT & SAMPLER =====
static void init_ina_all() {
  Wire.begin();           // Due: SDA=20, SCL=21
  delay(5);

  uint8_t mask = 0;
  for (uint8_t i=0; i<INA_COUNT; ++i) {
    bool ok = INA[i].begin(INA_ADDRS[i], &Wire);
    if (ok) { setFastModeIfAvailable(i); mask |= (1u << i); }
  }
  noInterrupts();
  g_ina_ok_mask = mask;
  if (mask) g_flags |= 0x01; else g_flags &= ~0x01;  // bit0: any INA present
  interrupts();
}

// periodic sampler (reads all sensors; computes R and P from INA — kept for cache)
static void sample_task_all() {
  static uint32_t next_due = 0;
  const uint32_t now = millis();
  if ((int32_t)(now - next_due) < 0) return;
  next_due = now + SAMPLE_PERIOD_MS;

  uint8_t mask; noInterrupts(); mask = g_ina_ok_mask; interrupts();
  if (!mask) return;

  for (uint8_t i=0; i<INA_COUNT; ++i) {
    if (!(mask & (1u << i))) continue;

    int32_t V_mV = -1, I_mA = 0, R_mOhm = 0, P_mW = 0;

    float v = INA[i].getBusVoltage_V();   // Volts
    (void)v; // used below
    float c = INA[i].getCurrent_mA();     // mA

    if (!isnan(v) && !isnan(c)) {
      V_mV = (int32_t)lrintf(v * 1000.0f);
      I_mA = (int32_t)lrintf(c);
    }

    if (V_mV >= 0) {
      if (I_mA != 0) {
        int64_t tmp = ((int64_t)V_mV * 1000) / (int64_t)I_mA; // mΩ
        if (tmp > INT32_MAX) tmp = INT32_MAX;
        if (tmp < INT32_MIN) tmp = INT32_MIN;
        R_mOhm = (int32_t)tmp;
      } else {
        R_mOhm = 0;
      }
      int64_t mw = ((int64_t)V_mV * (int64_t)I_mA) / 1000;     // mW
      if (mw > INT32_MAX) mw = INT32_MAX;
      if (mw < INT32_MIN) mw = INT32_MIN;
      P_mW = (int32_t)mw;
    } else {
      R_mOhm = 0; P_mW = 0;
    }

    noInterrupts();
    g_V_mV[i] = V_mV; g_I_mA[i] = I_mA; g_R_mOhm[i] = R_mOhm; g_P_mW[i] = P_mW;
    g_sample_ms[i] = now; g_sample_seq[i]++; g_seq_global++;
    interrupts();
  }

  // Update flags bit1 based on active sensor validity
  uint8_t ai; int32_t vchk;
  noInterrupts(); ai = g_active_idx; vchk = g_V_mV[ai]; interrupts();
  if (vchk >= 0) g_flags |= 0x02; else g_flags &= ~0x02;
}

// ===== LCD HELPERS =====
static void lcd_print_fixed_len(const String &s, uint8_t width = 20){
  for (uint8_t i = 0; i < width; ++i)
    lcd.print(i < s.length() ? s[i] : ' ');
}
static String relays_line(){
  uint16_t rb;
  noInterrupts(); rb = g_relay_bits; interrupts();
  String s = "Q:"; s.reserve(16);
  for (uint8_t i = 0; i < RELAY_COUNT; ++i)
    s += ((rb >> i) & 1u) ? '1' : '0';
  return s;
}
static void mv_to_v1dec_4ch(int32_t mV, char out4[5]) {
  if (mV < 0) { out4[0]='-'; out4[1]='-'; out4[2]='.'; out4[3]='-'; out4[4]='\0'; return; }
  long vi  = mV / 1000;
  long rem = mV % 1000;
  long d1  = (rem + 50) / 100;
  if (d1 >= 10) { vi += 1; d1 = 0; }
  if (vi > 99) { vi = 99; d1 = 9; }
  out4[0] = (vi >= 10) ? '0' + (vi/10)%10 : ' ';
  out4[1] = '0' + (vi % 10);
  out4[2] = '.';
  out4[3] = '0' + (d1 % 10);
  out4[4] = '\0';
}

// "xx.xxx" (A units, 3 decimals)
// Buffer must be at least char out[8] to fit "99.999" + '\0'
static void mA_to_str_3dp(int32_t mA, char out[8]) {
  if (mA < 0) { memcpy(out, "-.---", 6); return; }
  long A_int = mA / 1000L;           // whole amps
  long d3    = labs(mA % 1000L);     // thousandths (0..999)
  if (A_int > 99) { memcpy(out, "99.999", 7); return; }
  if (A_int >= 10) {
    out[0] = '0' + (int)((A_int / 10) % 10);
    out[1] = '0' + (int)(A_int % 10);
    out[2] = '.';
    out[3] = '0' + (int)(d3 / 100);
    out[4] = '0' + (int)((d3 / 10) % 10);
    out[5] = '0' + (int)(d3 % 10);
    out[6] = '\0';
  } else {
    out[0] = '0' + (int)(A_int % 10);
    out[1] = '.';
    out[2] = '0' + (int)(d3 / 100);
    out[3] = '0' + (int)((d3 / 10) % 10);
    out[4] = '0' + (int)(d3 % 10);
    out[5] = '\0';
  }
}

// === 3-cell triangle logo glyphs (monochrome approximation) ===
byte GL_TOP[8] = {
  B01110,
  B10001,
  B10000,
  B10001,
  B01110,
  B00000,
  B00000,
  B00000,
};
byte GL_BL[8] = {
  B01110,
  B10011,
  B10101,
  B11001,
  B01110,
  B00000,
  B00000,
  B00000,
};
byte GL_BR[8] = {
  B01110,
  B11001,
  B10101,
  B10011,
  B01110,
  B00000,
  B00000,
  B00000,
};
static uint8_t  logo_phase = 0;          // 0..2
static const uint16_t LOGO_PERIOD_MS = 350;
static const uint8_t LCD_COLS = 20;   // 20x4
long lastAction = 0;

static void update_lcd_fixed() {
  if (g_display_mode != MODE_NORMAL) return;

  char v1[5], v2[5], v3[5];
  int32_t V1, V2, V3;
  noInterrupts(); V1 = g_V_mV[0]; V2 = g_V_mV[1]; V3 = g_V_mV[2]; interrupts();
  mv_to_v1dec_4ch(V1, v1);   // "VV.V"
  mv_to_v1dec_4ch(V2, v2);
  mv_to_v1dec_4ch(V3, v3);

  char i1[8], i2[8], i3[8];
  int32_t I1, I2, I3;
  noInterrupts(); I1 = g_I_mA[0]; I2 = g_I_mA[1]; I3 = g_I_mA[2]; interrupts();
  mA_to_str_3dp(I1, i1);     // "AA.ddd"
  mA_to_str_3dp(I2, i2);
  mA_to_str_3dp(I3, i3);

  char line1[LCD_COLS + 1];
  char line2[LCD_COLS + 1];
  char line3[LCD_COLS + 1];

  snprintf(line1, sizeof(line1), "PWR:%sV %sA", v1, i1);
  snprintf(line2, sizeof(line2), "ELE:%sV %sA", v2, i2);
  snprintf(line3, sizeof(line3), "BRK:%sV %sA", v3, i3);

  lcd.setCursor(0, 0); lcd_print_fixed_len(String(line1), LCD_COLS);
  lcd.setCursor(0, 1); lcd_print_fixed_len(String(line2), LCD_COLS);
  lcd.setCursor(0, 2); lcd_print_fixed_len(String(line3), LCD_COLS-3);


  
  if ((uint32_t)(millis() - lastAction) >= LOGO_PERIOD_MS) {
    lastAction = millis();
    uint8_t top = logo_phase;               // 0,1,2
    uint8_t bl  = (logo_phase + 1) % 3;     // 1,2,0
    uint8_t br  = (logo_phase + 2) % 3;     // 2,0,1
    lcd.setCursor(18, 2); lcd.write(top);   // top cell
    lcd.setCursor(17, 3); lcd.write(bl);    // bottom-left
    lcd.setCursor(19, 3); lcd.write(br);    // bottom-right
    logo_phase = (logo_phase + 1) % 3;
  }

  lcd.setCursor(0,3); lcd_print_fixed_len(String("Status:"), 7);
  lcd.setCursor(8,3); lcd_print_fixed_len(String(g_paused ? "PAUSED" : "OK   "), 6);
}

// ===== RESPONDERS (ACTIVE sensor for I,V,P; R from A1 divider) =====
static void rsp_state() {
  int32_t I,V,R_dummy,P; uint32_t t,seq;
  snapshot_active(I,V,R_dummy,P,t,seq);
  int32_t Rext = measureResistance_mOhm();     // A1 divider
  uint8_t pl[15];
  uint16_t rb; uint8_t fl;
  noInterrupts(); rb=g_relay_bits; fl=g_flags; interrupts();
  le16(pl+0,  rb);
  le32(pl+2,  Rext);
  le32(pl+6,  I);
  le32(pl+10, V);
  pl[14] = fl;
  FrameWriter fw; fw.begin(RSP_STATE, sizeof(pl)); fw.write(pl, sizeof(pl)); fw.end();
}

static void rsp_relays() {
  uint8_t pl[2];
  uint16_t rb; noInterrupts(); rb=g_relay_bits; interrupts();
  le16(pl, rb);
  FrameWriter fw; fw.begin(RSP_RELAYS, 2); fw.write(pl, 2); fw.end();
}

static void rsp_meas_single() {
  int32_t I,V,R_dummy,P; uint32_t t,seq;
  snapshot_active(I,V,R_dummy,P,t,seq);
  int32_t Rext = measureResistance_mOhm();
  uint8_t pl[12]; le32(pl+0, I); le32(pl+4, V); le32(pl+8, Rext);
  FrameWriter fw; fw.begin(RSP_MEAS, sizeof(pl)); fw.write(pl, sizeof(pl)); fw.end();
}

static void rsp_meas_n(uint16_t N) {
  const uint16_t sample_bytes = 12;
  const uint16_t total = (uint16_t)(N * sample_bytes);
  FrameWriter fw; fw.begin(RSP_MEAS_N, total);

  uint8_t buf[12];
  uint32_t last_seq; noInterrupts(); last_seq = g_seq_global; interrupts();

  for (uint16_t i=0; i<N; ++i) {
    while (true) {
      sample_task_all();
      uint32_t seq; noInterrupts(); seq = g_seq_global; interrupts();
      if (seq != last_seq) { last_seq = seq; break; }
      delayMicroseconds(200);
    }
    int32_t I,V,R_dummy,P; uint32_t t,seqa;
    snapshot_active(I,V,R_dummy,P,t,seqa);
    int32_t Rext = measureResistance_mOhm();
    le32(buf+0, I); le32(buf+4, V); le32(buf+8, Rext);
    fw.write(buf, sizeof(buf));
  }
  fw.end();
}

static void rsp_voltage()    { int32_t I,V,Rd,P; uint32_t t,seq; snapshot_active(I,V,Rd,P,t,seq); rsp_i32(RSP_VOLTAGE,    V); }
static void rsp_current()    { int32_t I,V,Rd,P; uint32_t t,seq; snapshot_active(I,V,Rd,P,t,seq); rsp_i32(RSP_CURRENT,    I); }
static void rsp_resistance() { int32_t Rext = measureResistance_mOhm(); rsp_i32(RSP_RESISTANCE, Rext); }
static void rsp_power()      { int32_t I,V,Rd,P; uint32_t t,seq; snapshot_active(I,V,Rd,P,t,seq); rsp_i32(RSP_POWER,      P); }

// Active sensor helpers
static void rsp_active_sensor() {
  uint8_t pl[1]; noInterrupts(); pl[0] = g_active_idx; interrupts();
  FrameWriter fw; fw.begin(RSP_ACTIVE_SENSOR, 1); fw.write(pl, 1); fw.end();
}
static void set_active_sensor(uint8_t idx) {
  uint8_t applied;
  noInterrupts();
  if (idx < INA_COUNT && (g_ina_ok_mask & (1u<<idx))) g_active_idx = idx;
  applied = g_active_idx;
  interrupts();
  uint8_t pl[1] = { applied };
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

    // NEW: PAUSE — latch current relays, enter hold mode, persist across soft reset
    case CMD_PAUSE: {
      uint16_t rb; noInterrupts(); rb = g_relay_bits; interrupts();
      g_paused = true;
      nv_store(rb, true);
      FrameWriter fw; fw.begin(RSP_PAUSE, 0); fw.end();
      return;
    }
    // NEW: RESUME — leave hold mode, keep current relays, clear hold flag in NV
    case CMD_RESUME: {
      g_paused = false;
      uint16_t rb; noInterrupts(); rb = g_relay_bits; interrupts();
      nv_store(rb, false);
      FrameWriter fw; fw.begin(RSP_RESUME, 0); fw.end();
      return;
    }

    case CMD_SET_RELAYS_MASK: {
      if (ln>=2){
        if (!g_paused) {
          uint16_t m = (uint16_t)pl[0] | ((uint16_t)pl[1] << 8);
          noInterrupts(); g_relay_bits = m; interrupts();
          apply_relays(m);
          nv_store(m, false); // remember last applied mask (not in hold mode)
        }
        uint16_t echo; noInterrupts(); echo = g_relay_bits; interrupts();
        uint8_t ack[2]; le16(ack, echo);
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

static void draw_estop_screen() {
  const uint8_t W = LCD_COLS; // 20 for your 20x4
  lcd.setCursor(0,0); lcd_print_fixed_len(String(" !!!  EMERGENCY  !!! "), W);
  lcd.setCursor(0,2); lcd_print_fixed_len(String("   E-STOP IS PRESSED   "), W);
}
long lastESTOP = 0;
static const uint16_t ESTOP_PERIOD_MS = 450;

static inline void estop_trip() {
  // 1) Immediately switch OFF q1 & q2 (bits 0,1), leave others as-is
  uint16_t m1;
  noInterrupts();
  m1 = g_relay_bits & ~((1u << 0) | (1u << 1));  // clear q1, q2
  g_relay_bits = m1;
  interrupts();
  apply_relays(m1);

  // 2) After ~450 ms, switch OFF the rest of the relays
  static uint32_t t0 = 0;
  if ((uint32_t)(millis() - t0) >= ESTOP_PERIOD_MS) {
    t0 = millis();
    noInterrupts();
    g_relay_bits = 0;
    interrupts();
    apply_relays(0);
  }

  // E-STOP cancels hold state and any saved NV restore
  nv_clear();
  g_paused = false;
}

// ===== SETUP / LOOP =====
void setup() {
  for (uint8_t i=0;i<RELAY_COUNT;i++){ pinMode(relayPins[i], OUTPUT); digitalWrite(relayPins[i], LOW); }
  BIN.begin(115200);          // ignored on Native USB, harmless
  Wire.begin();
  Wire.setClock(100000);
  analogReadResolution(12);   // Due ADC resolution
  pinMode(RESISTOR_SENSOR_PIN, INPUT);
  pinMode(E_STOP, INPUT_PULLUP);
  init_ina_all();             // probe & configure INA237s
  lcd.begin(20, 4);
  lcd.clear();
  lcd.createChar(0, GL_TOP);
  lcd.createChar(1, GL_BL);
  lcd.createChar(2, GL_BR);

  // Restore last relay state if we boot into HOLD (soft reset only)
  uint16_t boot_bits; bool boot_hold;
  if (nv_load(boot_bits, boot_hold) && boot_hold) {
    noInterrupts(); g_relay_bits = boot_bits; interrupts();
    apply_relays(boot_bits);
    g_paused = true;          // start in paused/hold mode
  }
}

void loop() {
  pump_serial();       // keep protocol responsive
  sample_task_all();   // keep sampling fresh
  update_lcd_fixed();

  const bool e_now = (digitalRead(E_STOP) == LOW); // pressed=LOW
  
  if (e_now) {
    if (g_display_mode != MODE_ESTOP) { g_display_mode = MODE_ESTOP; lcd.clear(); }
    estop_trip();                  // enforce relay safety
    draw_estop_screen();           // show dedicated E-STOP page
    
  } else {
    if (g_display_mode != MODE_NORMAL) {
      g_display_mode = MODE_NORMAL;
      lcd.clear();
      update_lcd_fixed();
    } else {
      update_lcd_fixed();
    }
  }

  e_stop_last = e_now;
}
