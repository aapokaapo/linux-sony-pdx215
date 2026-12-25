# SPDX-License-Identifier: GPL-2.0-only
"""Run the Sagami PAN decoder and worker with mock Type-C and DRM endpoints."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
patch, = (root/'patches').rglob('pan.patch')
added = '\n'.join(line[1:] for line in patch.read_text().splitlines() if line.startswith('+'))
code = added[added.index('static bool pdx215_pan_match'):]
code = code[:code.index('\n}', code.index('static void pdx215_pan_worker')) + 2]
stub = r"""
#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#include <stdio.h>
typedef uint8_t u8;
typedef uint32_t u32, __le32;
#define le32_to_cpu(x) (x)
#define module_param(...)
#define MODULE_PARM_DESC(...)
#define BIT(n) (1U << (n))
#define GENMASK(a,b) 63
#define IS_ENABLED(x) enabled
#define READ_ONCE(x) (x)
#define xchg(addr,v) __atomic_exchange_n(addr,v,__ATOMIC_SEQ_CST)
#define to_delayed_work(w) (w)
#define container_of(w,t,m) ((t *)(w))
#define dev_warn_ratelimited(...) ((void)0)
enum { PMIC_GLINK_OWNER_USBC_PAN=32780, PMIC_GLINK_NOTIFY=2,
 USB_TYPEC_DP_SID=0xff01, USBC_NOTIFY_IND=0x16, ALTMODE_PAN_ACK=0x11,
 MUX_CTRL_STATE_NO_CONN=0, MUX_CTRL_STATE_USB3_ONLY=1, MUX_CTRL_STATE_DP4LN=2,
 MUX_CTRL_STATE_USB3_DP=3, DPAM_HPD_D=4, DP_PIN_ASSIGN_D=3,
 TYPEC_STATE_SAFE=0, TYPEC_DP_STATE_D=5, TYPEC_ORIENTATION_NORMAL=1,
 TYPEC_ORIENTATION_REVERSE=2, DP_STATUS_ENABLED=8, DP_STATUS_HPD_STATE=128,
 DP_STATUS_IRQ_HPD=256, connector_status_connected=1, connector_status_disconnected=2 };
#define DP_CONF_SET_PIN_ASSIGN(v) ((v) << 8)
struct pmic_glink_hdr { u32 owner, type, opcode; };
struct typec_displayport_data { u32 status, conf; };
struct typec_mux_state { int mode; void *alt; struct typec_displayport_data *data; };
struct bridge { int dev; };
struct pmic_glink_altmode_port {
 void *altmode, *typec_switch, *typec_mux, *typec_retimer;
 struct bridge *bridge;
 int dp_alt;
};
struct work_struct { int unused; };
struct pmic_glink_altmode {
 struct work_struct pdx_pan;
 struct pmic_glink_altmode_port ports[1];
 unsigned int pdx_event;
 bool pdx_up, pdx_routed;
};
static bool enabled=true;
static int direction, mode, hpd, acks, error, status, changes;
static int typec_switch_set(void *sw, int orientation) {
 assert(sw); direction=orientation; return error == 1;
}
static int typec_mux_set(void *mux, struct typec_mux_state *s) {
 assert(mux); changes++;
 if (s->mode == TYPEC_DP_STATE_D) {
  assert(s->alt && s->data && s->data->conf == 0x800);
  if (error == 2) return -1;
  status=s->data->status;
 } else {
  assert(s->mode == TYPEC_STATE_SAFE && !s->alt && !s->data);
  if (error == 3) return -1;
 }
 mode=s->mode;
 return 0;
}
static void drm_aux_hpd_bridge_notify(int *dev, int state) {
 assert(dev); hpd=state;
}
static int pmic_glink_altmode_request(struct pmic_glink_altmode *a, int cmd, int idx) {
 assert(a->pdx_up && cmd==ALTMODE_PAN_ACK && idx==0);
 acks++; return 0;
}
"""
cases = r"""
int main(void) {
 struct { struct pmic_glink_hdr hdr; u8 p[24]; } m={{32780,2,0xff010016},{0}};
 struct bridge b={};
 struct pmic_glink_altmode a={.pdx_up=true,.ports={{&b,&b,&b,NULL,&b,0}}};
 for (int i=0;i<64;i++) assert(pdx215_pan_match(&m,i)==(i==36));
 m.p[0]=1; assert(!pdx215_pan_match(&m,36)); m.p[0]=0;
 m.hdr.opcode++; assert(!pdx215_pan_match(&m,36)); m.hdr.opcode--;
 m.p[2]=3; m.p[8]=0x44;
 assert(pdx215_pan_event(m.p)==PDX_ACK);
 pdx215_dp=true; enabled=false; assert(pdx215_pan_event(m.p)==PDX_ACK); enabled=true;
 for(int cc=0;cc<4;cc++) for(int mux=0;mux<6;mux++) for(int dp=0;dp<256;dp++) {
  m.p[1]=cc; m.p[2]=mux; m.p[8]=dp;
  unsigned int ev=pdx215_pan_event(m.p);
  assert(ev & PDX_ACK);
  assert(!!(ev & PDX_ROUTE)==(cc<2 && mux==3 && (dp==4 || dp==68 || dp==196)));
 }
 for(int cc=0;cc<2;cc++) {
  m.p[1]=cc; m.p[2]=3; m.p[8]=0xc4;
  a.pdx_event=pdx215_pan_event(m.p);
  pdx215_pan_worker(&a.pdx_pan);
  assert(direction==cc+1 && mode==TYPEC_DP_STATE_D && a.pdx_routed);
  assert(hpd==1 && status==(8|128|256));
  m.p[8]=4; a.pdx_event=pdx215_pan_event(m.p);
  pdx215_pan_worker(&a.pdx_pan);
  assert(hpd==2 && status==8 && a.pdx_routed);
  m.p[8]=0; a.pdx_event=pdx215_pan_event(m.p);
  pdx215_pan_worker(&a.pdx_pan);
  assert(!mode && !a.pdx_routed && hpd==2);
 }
 assert(acks==6);
 for(error=1;error<=2;error++) {
  a.pdx_event=PDX_ACK|PDX_ROUTE|PDX_HPD;
  pdx215_pan_worker(&a.pdx_pan);
  assert(!mode && !a.pdx_routed && hpd==2);
 }
 error=0; a.pdx_event=PDX_ROUTE|PDX_HPD|PDX_ACK;
 pdx215_pan_worker(&a.pdx_pan);
 assert(acks==9 && a.pdx_routed);
 a.pdx_up=false; error=3;
 pdx215_pan_worker(&a.pdx_pan);
 assert(a.pdx_routed && hpd==2 && acks==9);
 error=0; pdx215_pan_worker(&a.pdx_pan);
 assert(!a.pdx_routed && !mode && acks==9);
 int prev=changes;
 a.pdx_up=true; a.pdx_event=PDX_ACK;
 pdx215_pan_worker(&a.pdx_pan);
 assert(prev==changes && acks==10);
 puts("Sagami PAN: 6144 combinations, HPD, both orientations, detach, errors and PDR OK");
}
"""
with tempfile.TemporaryDirectory() as work:
    exe = Path(work)/'pan'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-O2',
                    '-x', 'c', '-', '-o', exe], input=stub+code+cases, text=True, check=True)
    subprocess.run([exe], check=True)
