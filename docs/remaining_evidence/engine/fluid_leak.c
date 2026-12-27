// FluidSynth만 써서 신스를 만들고 지울 때 남는 힙(SONARIA 코드 없음)
#include <fluidsynth.h>
#include <malloc.h>
#include <stdio.h>
static size_t used(void){ struct mallinfo2 m = mallinfo2(); return m.uordblks + m.hblkhd; }
static void once(void){ fluid_settings_t* s=new_fluid_settings(); fluid_synth_t* y=new_fluid_synth(s);
  fluid_synth_sfload(y,"/usr/share/sounds/sf2/FluidR3_GM.sf2",0); fluid_synth_program_change(y,0,48); delete_fluid_synth(y); delete_fluid_settings(s);}
int main(void){ for(int i=0;i<5;i++) once(); size_t a=used(); for(int i=0;i<100;i++) once(); printf("bytes_per_iter=%.1f\n",(used()-a)/100.0); return 0; }
