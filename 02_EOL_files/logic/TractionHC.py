import time
import datetime
import struct
import pandas as pd 
from threading import Timer
time_ite = 0
count = 0

df1 = pd.DataFrame()

def traction_feedback_HC(set_point,time_dur,i_node,i_dmm,set_point_rpm):
    
    class RepeatTimer(Timer):
                    def run(self):
                        while not self.finished.wait(self.interval):
                            self.function(*self.args, **self.kwargs)
                            
                            
                            
                            
                            
    node = i_node
    dmm = i_dmm
    time_now = datetime.datetime.now()
    temp_list = []
    fd_list = []
    st_list = []
    strpm_list = []
    time_list = []
    cur_list = []
    rmscur_list = []
    global time_ite                        
    
    #ModesOfOperation = node.sdo.download(0x6060, 0, 3)
    rpm_byte = int.to_bytes(set_point, 4, byteorder='little',signed=True)
    velocity_tr = node.sdo.download(0x60FF, 0, rpm_byte)
    print("\n Testing at set point =", set_point, "       testing period(S) = ", time_dur)
    
    
    def measure():
        
                global time_ite
                global count
                global df1
                
                



                if count <time_dur+0.5:
                #if count <8.5:
                
                    # measuring temperature
                    temp_fb = node.sdo.upload(0x300D, 0x01)
                    ain = int.from_bytes(temp_fb, byteorder='little', signed=True)
                    ainf = struct.unpack('>f', ain.to_bytes(4, byteorder='big'))[0]
                    r2 = 1000/((5/ainf)-1)
                    rkty = 1/((1/r2)-(1/3740))
                    temp_kty = (rkty-815)/7,9
                    temp_list.append(temp_kty)

                    # measuring velocity
                   
                    velocity_fb = node.sdo.upload(0x606C, 0x00)
                    vel_int = int.from_bytes(velocity_fb, byteorder='little', signed=True)
                    fd_list.append((vel_int/4096)*60)


                    #use 3113
                    #getting RMS current 
                    rmscurrent_fb = node.sdo.upload(0x30D3, 0x00)
                    rmscur = int.from_bytes(rmscurrent_fb, byteorder='little', signed=True)
                    rmscur_list.append(rmscur/1000)


                    #Measuring Current from Regol 
                    #cur = float(dmm.query(":MEASure:CURRent:DC?")) * 1000
                    vol = float(dmm.query(":MEASure:VOLTage:DC?"))*1000
                    cur = (40/60)*vol
                    cur_list.append(cur)


                    #set point 
                    strpm_list.append(set_point_rpm)
                    st_list.append(set_point)

                    time_list.append(time_ite)
                    time_ite = time_ite+0.5
                    count = count + 0.5

                    print(".", end=' ')




                else:
                    timer.cancel()

                    print("\n ended")

                    data = {'time(S)': time_list, 'set point': strpm_list, 'Traction feedback': fd_list, 'current A': cur_list,'RMS current': rmscur_list, 'temperature':temp_list }
                    df1 = pd.DataFrame(data)
                    #print(df1)
                    time_ite = time_ite-0.5
                    count =0

    
    
    timer = RepeatTimer(0.5,measure)
    
    timer.start()
    timer.join()
    
    return df1
    
    
    
def update_timeteration(x):
    global time_ite
    time_ite = x
    print("updated time iteration")    