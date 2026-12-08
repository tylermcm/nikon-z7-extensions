/* SPDX-License-Identifier: MIT. Host-only stage diagnostics; no native AF calls. */
#include <stdio.h>
#include <stdint.h>
#include Z7DET_SOURCE
int z72_subject_af_current(z72_u32 epoch){return epoch==1u;}
int z72_subject_af_prepare(void){return 0;}
int z72_subject_af_start_task(struct z72_subject_af_task *task,unsigned affinity,void (*entry)(void *))
{(void)task;(void)affinity;(void)entry;return 0;}
int main(int argc,char **argv){
 if(argc!=3)return 2;
 FILE *in=fopen(argv[1],"rb"),*out=fopen(argv[2],"wx");if(!in||!out)return 3;
 static unsigned char frame[384*256];unsigned n=0;
 for(;;){size_t got=fread(frame,1,sizeof frame,in);if(!got){if(ferror(in))return 4;break;}if(got!=sizeof frame)return 4;
  struct bird_proposal p=bird_cascade_propose(frame,0,0,384,256);
  struct bird_local local={{0,0,0,-32768},{0,0,0,-32768}};
  if(p.step)local=bird_cascade_locate(frame,&p,0,0,384,256);
  struct z72_subject_af_roi roi={0,0,384,256};struct z72_subject_af_hit hit={0};
  int accepted=bird_detector.detect(frame,&roi,1,&hit);
  if(fprintf(out,"{\"frame\":%u,\"body\":[%d,%d,%d,%u,%u,%u,%u],\"head\":[%d,%d,%d,%d],\"small\":[%d,%d,%d,%d],\"shipped_accepted\":%s,\"shipped_q16\":[%u,%u,%u,%u],\"gates\":[%d,%d,%d]}\n",
   n++,p.x,p.y,p.score,p.left,p.top,p.step,p.side,local.head.x,local.head.y,local.head.side,local.head.score,
   local.small.x,local.small.y,local.small.side,local.small.score,accepted?"true":"false",hit.x,hit.y,hit.width,hit.height,BIRD_BODY_GATE,BIRD_HEAD_GATE,BIRD_SMALL_GATE)<0)return 5;
 }
 if(fclose(in)||fclose(out))return 6;return 0;
}
