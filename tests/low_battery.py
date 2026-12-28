# SPDX-License-Identifier: GPL-2.0-only
"""Run the actual empty-battery predicates against simulated GLINK replies."""
from pathlib import Path
import subprocess
import tempfile

base = Path(__file__).resolve().parents[1] / 'patches'
patch, = base.rglob('fcc.patch')
added = '\n'.join(line[1:] for line in patch.read_text().splitlines() if line.startswith('+'))
decision = added[added.index('static int pdx_empty_read'):added.index('static void pdx_care_work')]
assert 'b->empty_since = 0;' in added.split('if (epoch != b->care_epoch) {')[1].split('}')[0]
assert 'orderly_poweroff(false);' in added
capture = added[added.index('if (READ_ONCE(battmgr->fcc_client) && !battmgr->error'):].split('\n\t}',1)[0] + '\n}'
mock = r"""
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
typedef uint32_t u32;
typedef uint64_t u64;
#define guard(x) (void)
#define lockdep_assert_held(x) ((void)0)
#define READ_ONCE(x) (x)
#define atomic_read(x) (*(x))
#define ktime_get_boottime_seconds() now_s
enum { BATTMGR_BAT_PROPERTY_GET=0x30, BATTMGR_USB_PROPERTY_GET=0x32,
       BATTMGR_WLS_PROPERTY_GET=0x34, BATT_STATUS=0, BATT_PRESENT=2,
       BATT_CAPACITY=4, USB_ONLINE=0, WLS_ONLINE=0,
       POWER_SUPPLY_STATUS_DISCHARGING=2, POWER_SUPPLY_STATUS_NOT_CHARGING=3 };
struct qcom_battmgr {
 int fcc_client, error, lock, care_rc, care_online, service_up, care_epoch, fcc_epoch;
 u32 sample_opcode, sample_property, sample_value;
 u64 empty_since;
};
#define le32_to_cpu(x) (x)
#define PMIC_GLINK_REQ_RESP 1
struct reply {
 struct { u32 type; } hdr;
 struct { u32 property, value, result; } intval;
};
static void receive(struct qcom_battmgr *battmgr, u32 opcode, struct reply *resp, size_t payload_len)
{
""" + capture + r"""
}
static u64 now_s;
static u32 soc, usb, wls, present=1, status=2;
static int error, requests;
static int qcom_battmgr_request_property(struct qcom_battmgr *b, u32 op, u32 id, int value)
{
 assert(!value);
 requests++;
 if (error==1) return -ETIMEDOUT;
 if (error==2) return 0;
 struct reply r = { .hdr.type=error==6?2:1, .intval.property=id+(error==4),
   .intval.value=op==0x34?wls:op==0x32?usb:id==4?soc:id==2?present:status };
 b->error=error==7;
 receive(b,op+(error==3),&r,sizeof(r.intval)-(error==8));
 if (error==5) b->fcc_epoch++;
 return 0;
}
"""
tests = r"""
int main(void)
{
 struct qcom_battmgr b={.service_up=1,.fcc_client=1};
 now_s=12;
 for (soc=1;soc<=10000;soc++) {
  assert(!pdx_empty_confirmed(&b) && !b.empty_since);
 }
 soc=0;
 for(error=1;error<=8;error++){
  b.empty_since=1;
  assert(!pdx_empty_confirmed(&b) && !b.empty_since);
 }
 error=0;
 b.care_epoch=b.fcc_epoch;
 #define CANCEL(x,val,reset) do { \
   x=val; b.empty_since=1; assert(!pdx_empty_confirmed(&b) && !b.empty_since); x=reset; \
 } while (0)
 CANCEL(usb,1,0); CANCEL(wls,1,0); CANCEL(present,0,1);
 CANCEL(status,0,2); CANCEL(status,1,2); CANCEL(status,4,2);
 CANCEL(soc,UINT_MAX,0); CANCEL(b.service_up,0,1);
 requests=0;
 CANCEL(b.care_online,1,0); CANCEL(b.care_rc,-EIO,0);
 assert(requests==0);
 assert(!pdx_empty_confirmed(&b));
 now_s+=21;
 assert(!pdx_empty_confirmed(&b));
 now_s+=11;
 assert(pdx_empty_confirmed(&b) && !b.empty_since);
 status=3;
 assert(!pdx_empty_confirmed(&b));
 now_s+=11;
 assert(pdx_empty_confirmed(&b));
}
"""
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp)/'test'
    subprocess.run(['cc','-Wall','-Wextra','-Werror','-x','c','-','-o',exe],
                   input=mock+decision+tests, text=True, check=True)
    subprocess.run([exe], check=True)
print('Battery shutdown: raw SOC, unplugged confirmation, reply errors and restart OK')
