"""v1 bring-up: how much of W1's noise the crossed diodes pass, from tx_path_noise.py's readings.  No hardware.
Usage: tx_path_model.py          reads 2026-12-24_noise_source/ and the probe's S11 of 2026-12-20
One leg of the transmitter as a circuit: amplifier, 4.99 ohm, diode pair, cable and switch capacitance to ground, T/R switch, probe (its
measured S11), receiver.  Fitted to three switch states at 11 frequencies.  The receiver's gain comes from its noise with W1 unplugged, taken
as the probe's thermal noise and a noise figure NF; if the receiver makes more noise than that, its gain is lower and the diodes pass more.
A pair is modelled as a capacitor (C) or as 3 pF and a resistor (R): at one band the two cannot be told apart."""
import pathlib

import numpy as np
from scipy.optimize import least_squares
B=str(pathlib.Path(__file__).resolve().parent.parent) + "/"
D=np.load(B+"2026-12-24_noise_source/tx_path.npz"); O=np.load(B+"2026-12-24_noise_source/w1_off_at_afe.npz"); W=np.load(B+"2026-12-24_noise_source/w1_connected.npz"); s11=np.load(B+"2026-12-20_s11/live_last.npz")
fs=np.array([16.9,17.1,17.33,17.46,17.6,17.75,17.85,18.0,18.3,18.6,19.0])*1e6
at=lambda f,p,c:np.sqrt(np.median(p[np.abs(f-c)<4e4]))
m={k:np.array([at(D["f"],D[k],c) for c in fs]) for k in D.files if k!="f"}; off=np.array([at(O["f"],O["rx"],c) for c in fs]); con=np.array([at(W["f"],W["rx"],c) for c in fs])
s=np.interp(fs,s11["freqs_hz"],s11["s11"].real)+1j*np.interp(fs,s11["freqs_hz"],s11["s11"].imag)
print("S11 file covers",s11["freqs_hz"].min()/1e6,s11["freqs_hz"].max()/1e6)
def run(df,cable_deg=0.0,NF=2.7,Cd=3e-12,Rd=np.inf,C12=2.08e-12,C34=2.08e-12,Csh=39e-12,Ls=0.0):
    f0=fs-df                                        # today's tuning against the 20th
    g=np.interp(f0,s11["freqs_hz"],s11["s11"].real)+1j*np.interp(f0,s11["freqs_hz"],s11["s11"].imag); g=g*np.exp(1j*np.radians(cable_deg))
    Zport=50*(1+g)/(1-g); Zp=np.maximum(Zport.real-10,1)+1j*Zport.imag                 # per leg of 2 x 50: same number; RX switch 10 ohm removed
    w=2*np.pi*fs; J=1j*w; res={}
    F=10**(NF/10); G=off/(np.sqrt(4*1.38e-23*300*np.maximum(Zport.real,1)*F)*abs(50/(50+Zport)))
    for k,a,b in (("RX",0,1),("RX_+_SW1_+_SW2",1,1),("SW1_+_SW2_only",1,0)):
        y12=.1 if a else J*C12; y34=.1 if b else J*C34; yd=J*Cd+1/Rd
        v=np.zeros(len(fs),complex)
        for i in range(len(fs)):
            q=lambda x:x if np.isscalar(x) else x[i]
            Y=np.array([[.2+q(yd),-q(yd),0,0],[-q(yd),q(yd)+J[i]*Csh+q(y12),-q(y12),0],[0,-q(y12),q(y12)+1/Zp[i]+q(y34),-q(y34)],[0,0,-q(y34),q(y34)+.02]])
            v[i]=np.linalg.solve(Y,np.array([.1,0,0,0]))[3]
        r=2*abs(v)/np.sqrt(2)*110e-9*.5*2.5*8.5*G; res[k]=np.hypot(r,off if b else m["clamped"]*0+0.57e-6)
    return res,G
show=("RX","RX_+_SW1_+_SW2","SW1_+_SW2_only")
p=lambda v:" ".join(f"{x*1e6:6.1f}" for x in v)
print("MHz".ljust(28),p(fs/1e12)); print("W1 off".ljust(28),p(off)); print("connected, this morning".ljust(28),p(con))
for k in show: print(("meas "+k).ljust(28),p(m[k]))
r,G=run(0); print("gain dB",(20*np.log10(G)).round(0))
for k in show: print(("design "+k).ljust(28),p(r[k]))
for NF in (0,2.7,6):
  for kind in ("C","R"):
    def res(x):
        kw=dict(Cd=np.exp(x[0])*1e-12) if kind=="C" else dict(Rd=np.exp(x[0]))
        r,_=run(x[3]*1e5,x[4]*10,NF,C12=np.exp(x[1])*1e-12,C34=np.exp(x[2])*1e-12,**kw)
        return np.concatenate([np.log(r[k]/m[k]) for k in show]+[[x[3]*.1,x[4]*.1]])
    b=min((least_squares(res,[np.log(a),.7,.7,0,0]) for a in ((4.,30.) if kind=="C" else (300.,2000.))),key=lambda q:q.cost)
    print(f"NF {NF}: diode pair {np.exp(b.x[0]):.1f} {'pF' if kind=='C' else 'ohm + 3 pF'}, open TX switch {np.exp(b.x[1]):.1f} pF, open RX switch {np.exp(b.x[2]):.1f} pF, tuning {b.x[3]*100:+.0f} kHz, plane {b.x[4]*10:+.0f} deg; misfit {np.sqrt(np.mean(b.fun[:-2]**2))*8.69:.1f} dB")
print("closed over RX (W1's part), dB:",(20*np.log10(np.sqrt(m[show[1]]**2-off**2)/np.sqrt(np.maximum(m['RX']**2-off**2,1e-14)))).round(1))
print("noise loss dB, this morning / now:",(20*np.log10(con/off)).round(1),(20*np.log10(m['RX']/off)).round(1))
