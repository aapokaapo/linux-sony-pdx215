#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the actual PDX215 UID fallback with mock firmware on the host."""
import os
from pathlib import Path
import subprocess
import tempfile

patch = Path(__file__).resolve().parents[1] / 'patches/power/haven.patch'
added = '\n'.join(line[1:] for line in patch.read_text().splitlines()
                  if line.startswith('+') and not line.startswith('+++'))
start = added.index('static bool qcom_scm_pdx215_haven(')
fallback = added[start:added.index('\n}', start) + 2]

mock = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

typedef struct { uint32_t word[4]; } uuid_t;
struct arm_smccc_res { unsigned long a0, a1, a2, a3; };
struct device_node { int refs; };
static struct device_node psci;
static unsigned calls, reject;
static const uuid_t qc = {{0x19bd54bd, 0x0b37571b, 0x946f609b, 0x54539de6}};
static uuid_t reply;
#define ARM_SMCCC_VERSION_1_0 0x10000
#define SMCCC_CONDUIT_NONE 0
#define ARM_SMCCC_VENDOR_HYP_CALL_UID_FUNC_ID 0x8600ff01
#define arm_smccc_get_version() (ARM_SMCCC_VERSION_1_0 + (reject == 3))
#define arm_smccc_1_1_get_conduit() (reject == 4)
#define smccc_res_to_uuid(a, b, c, d) ((uuid_t){{a, b, c, d}})
#define uuid_equal(a, b) (!memcmp(a, b, sizeof(uuid_t)))

static bool of_machine_is_compatible(const char *id)
{
    if (!strcmp(id, "sony,pdx215-generic")) return reject != 1;
    assert(!strcmp(id, "qcom,sm8350"));
    return reject != 2;
}

static struct device_node *of_find_node_by_path(const char *path)
{
    assert(!strcmp(path, "/psci"));
    if (reject == 5) return NULL;
    psci.refs++;
    return &psci;
}

static int of_property_match_string(struct device_node *np, const char *prop, const char *val)
{
    assert(np == &psci && !strcmp(prop, "method") && !strcmp(val, "smc"));
    return reject == 6 ? -1 : reject == 7;
}

static void of_node_put(struct device_node *np) { np->refs--; }

static void arm_smccc_smc(unsigned id, int a, int b, int c, int d, int e, int f, int g,
                          struct arm_smccc_res *res)
{
    assert(id == 0x8600ff01 && !(a | b | c | d | e | f | g));
    calls++;
    *res = (struct arm_smccc_res){reply.word[0], reply.word[1], reply.word[2], reply.word[3]};
}
'''
cases = r'''
int main(void)
{
    reply = qc;
    for (reject = 1; reject <= 7; reject++) {
        assert(!qcom_scm_pdx215_haven(&qc));
        assert(!calls && !psci.refs);
    }
    reject = 0;
    for (int bit = 0; bit < 128; bit++) {
        reply = qc;
        reply.word[bit / 32] ^= UINT32_C(1) << (bit % 32);
        assert(!qcom_scm_pdx215_haven(&qc));
    }
    reply = qc;
    assert(qcom_scm_pdx215_haven(&qc));
    assert(calls == 129 && !psci.refs);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'haven'
    subprocess.run([os.environ.get('CC', 'cc'), '-std=c11', '-Wall', '-Wextra',
                    '-Werror', '-x', 'c', '-', '-o', exe],
                   input=mock + fallback + cases, text=True, check=True)
    subprocess.run([exe], check=True)
print('Haven discovery: 7 unsupported configurations, 128 wrong UIDs and exact match OK')
