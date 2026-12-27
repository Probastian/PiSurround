#include "../engine/dsp.h"
#include <stdio.h>
#include <math.h>
#include <string.h>
#include <stdlib.h>
static dsp_state s; static float in[NCH*48000], out[NCH*48000]; static unsigned char mu[48000]; static int bad;
#define OK(c, ...) do { int _k=(c); printf("%s ", _k?"ok  ":"FAIL"); printf(__VA_ARGS__); puts(""); bad += !_k; } while(0)
static dsp_params base(void){ dsp_params p; dsp_defaults(&p); p.volume_db=p.max_db=0; p.lfe_db=0; p.xover_hz=0; return p; }
static void go(dsp_params p, int multi){ dsp_init(&s,&p); s.vol=p.mute?0:powf(10,fminf(p.volume_db,p.max_db)/20); memset(mu,multi,sizeof mu); dsp_process(&s,in,mu,out,48000); }
static void tone(int c,float f,float a){ memset(in,0,sizeof in); for(int i=0;i<48000;i++) in[i*NCH+c]=a*sinf(2*M_PI*f*i/48000); }
static float lvl(int c){ double e=0; for(int i=24000;i<48000;i++) e+=out[i*NCH+c]*out[i*NCH+c]; return 10*log10(e/24000*2+1e-12); }
int main(void){
  dsp_params p=base(); tone(FL,1000,.5); go(p,1); OK(fabsf(lvl(FL)+6.02)<.05,"Durchgang %.2f dB",lvl(FL));
  p.xover_hz=150; tone(FL,40,.25); go(p,1); OK(lvl(FL)<-12-40&&fabsf(lvl(LFE)+12.04)<1,"Bass 40 Hz: Front %.1f, Sub %.1f",lvl(FL),lvl(LFE));
  tone(FL,150,.25); go(p,1); OK(fabsf(lvl(FL)+18.1)<.3&&fabsf(lvl(LFE)+18.1)<.5,"Trennfrequenz je -6 dB: %.1f / %.1f",lvl(FL),lvl(LFE));
  p=base(); p.volume_db=0; p.max_db=-10; tone(FL,1000,.5); go(p,1); OK(fabsf(lvl(FL)+16.02)<.05,"Maximallautstärke greift: %.2f",lvl(FL));
  p=base(); p.delay_ms[RL]=5; memset(in,0,sizeof in); in[100*NCH+RL]=.5; in[100*NCH+FL]=.5; go(p,1); int a=0,b=0; for(int i=0;i<48000;i++){ if(fabsf(out[i*NCH+FL])>.4)a=i; if(fabsf(out[i*NCH+RL])>.4)b=i; } OK(b-a==240,"Verzögerung %d Samples",b-a);
  p=base(); p.gain_db[FL]=12; tone(FL,1000,1); go(p,1); float pk=0; for(int i=0;i<48000*NCH;i++) pk=fmaxf(pk,fabsf(out[i])); OK(pk<=.951,"Limiter Spitze %.3f",pk);
  p=base(); p.eq[FL][0]=(eq_band){1,1000,-6,1,0}; tone(FL,1000,.5); go(p,1); OK(fabsf(lvl(FL)+12.02)<.05,"EQ -6 dB: %.2f",lvl(FL));
  p=base(); tone(FL,1000,.5); for(int i=0;i<48000;i++) in[i*NCH+FR]=in[i*NCH+FL]; go(p,0); OK(lvl(RL)<-90&&lvl(FC)>-10,"Mono-Sprache nur vorn: Center %.1f, hinten %.1f",lvl(FC),lvl(RL));
  for(int i=0;i<48000;i++) in[i*NCH+FR]=-in[i*NCH+FL]; go(p,0); OK(lvl(RL)>-12&&lvl(FC)<-90,"Raumanteil nach hinten: %.1f",lvl(RL));
  p.mute=1; go(p,1); pk=0; for(int i=0;i<48000*NCH;i++) pk=fmaxf(pk,fabsf(out[i])); OK(pk==0,"Stumm %.6f",pk);
  p=base(); p.bass_db=6; tone(FL,30,.1); go(p,1); float g1=lvl(FL)+20; tone(FL,5000,.1); go(p,1); OK(fabsf(g1-6)<.6&&fabsf(lvl(FL)+20)<.2,"Bassregler: 30 Hz %+.1f dB, 5 kHz %+.1f dB",g1,lvl(FL)+20);
  p=base(); p.treble_db=-6; tone(FL,16000,.1); go(p,1); g1=lvl(FL)+20; tone(FL,200,.1); go(p,1); OK(fabsf(g1+6)<.6&&fabsf(lvl(FL)+20)<.2,"Höhenregler: 16 kHz %+.1f dB, 200 Hz %+.1f dB",g1,lvl(FL)+20);
  p=base(); p.eq[FL][0]=(eq_band){1,100,6,.7,1}; tone(FL,25,.1); go(p,1); g1=lvl(FL)+20; p.eq_off=1; go(p,1); OK(fabsf(g1-6)<.6&&fabsf(lvl(FL)+20)<.1,"EQ-Regal %+.1f dB, Vergleich ohne EQ %+.1f dB",g1,lvl(FL)+20);
  p=base(); p.dialog_db=6; tone(FC,2500,.1); go(p,1); g1=lvl(FC)+20; tone(FL,2500,.1); go(p,1); OK(fabsf(g1-6)<.1&&fabsf(lvl(FL)+20)<.1,"Dialog: Center %+.1f dB, Front %+.1f dB",g1,lvl(FL)+20);
  p=base(); p.loudness=1; p.volume_db=-50; tone(FL,30,.1); go(p,1); g1=lvl(FL)+70; p.volume_db=-20; go(p,1); OK(g1>5&&fabsf(lvl(FL)+40)<.2,"Loudness: leise %+.1f dB Bass, laut %+.1f dB",g1,lvl(FL)+40);
  p=base(); p.night=2; tone(FL,1000,.01); go(p,1); g1=lvl(FL); tone(FL,1000,.8); go(p,1); OK(lvl(FL)-g1<24&&g1>-39,"Nachtmodus: Abstand laut/leise von 38 auf %.0f dB",lvl(FL)-g1);
  p=base(); p.trim_db=-6; tone(FL,1000,.5); go(p,1); OK(fabsf(lvl(FL)+12.02)<.05,"Quellenpegel %.2f",lvl(FL));
  p=base(); p.lipsync_ms=200; p.delay_ms[FL]=20; memset(in,0,sizeof in); in[100*NCH+FL]=.5; go(p,1); a=0; for(int i=0;i<48000;i++) if(fabsf(out[i*NCH+FL])>.4)a=i; OK(a==100+220*48,"Lippensync %d Samples",a-100);
  p=base(); p.subsonic_hz=25; tone(LFE,8,.25); go(p,1); OK(lvl(LFE)<-12-17,"Tiefbass-Schutz 8 Hz: %.1f",lvl(LFE));
  p=base(); p.bass_db=10; p.night=3; p.loudness=1; p.lfe_db=12; p.xover_hz=150; for(int i=0;i<48000*NCH;i++) in[i]=(rand()/(float)RAND_MAX*2-1); go(p,1); pk=0; for(int i=0;i<48000*NCH;i++) pk=fmaxf(pk,fabsf(out[i])); OK(pk<=.951,"Alles auf Anschlag bleibt begrenzt: %.3f",pk);
  p=base(); for(int i=0;i<48000*NCH;i++) in[i]=NAN; go(p,1); pk=0; for(int i=0;i<48000*NCH;i++) if(!(fabsf(out[i])<=1)) pk=9; tone(FL,1000,.5); dsp_process(&s,in,mu,out,48000); OK(pk==0&&lvl(FL)>-7,"Kaputte Eingabe erholt sich: %.1f",lvl(FL));
  return bad;
}
