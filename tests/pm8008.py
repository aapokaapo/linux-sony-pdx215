# SPDX-License-Identifier: GPL-2.0-only
"""Run the PM8008 DT callback with two independent regulator descriptors."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
patch, = (root / 'patches').rglob('pm8008.patch')
added = '\n'.join(line[1:] for line in patch.read_text().splitlines() if line.startswith('+'))
start = added.index('static int pm8008_parse_dropout')
callback = added[start:added.index('\n}', start) + 2]
assert 'desc->of_parse_cb = pm8008_parse_dropout;' in added

stub = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
typedef uint32_t u32;
struct device_node { int count, error; u32 value; };
struct regulator_desc { const char *name; int min_dropout_uV; };
struct pm8008_regulator { struct regulator_desc desc; };
struct regulator_config { void *driver_data; };
static int warnings;
#define dev_warn(dev, fmt, name, prop) do { assert(name); warnings++; } while (0)
static int of_property_present(struct device_node *np, const char *prop)
{
    assert(!strcmp(prop, "qcom,min-dropout-microvolt"));
    return np->count >= 0;
}
#define of_property_count_u32_elems(np, prop) ((np)->count)
#define of_property_read_u32(np, prop, ptr) (*(ptr) = (np)->value, (np)->error)
'''
test = r'''
int main(void)
{
    struct pm8008_regulator ldo[2] = {{{"ldo1", 225000}}, {{"ldo2", 225000}}};
    struct regulator_config config = {&ldo[0]};
    struct device_node nodes[] = {
        {-1, 0, 0}, {0, 0, 0}, {2, 0, 100000}, {1, -1, 100000},
        {1, 0, 69999}, {1, 0, 300001}, {1, 0, UINT32_MAX},
        {1, 0, 70000}, {1, 0, 300000}, {1, 0, 100000}
    };
    for (unsigned i = 0; i < sizeof(nodes)/sizeof(nodes[0]); i++) {
        ldo[0].desc.min_dropout_uV = 225000;
        warnings = 0;
        assert(!pm8008_parse_dropout(&nodes[i], &ldo[0].desc, &config));
        assert(warnings == (i > 0 && i < 7));
        assert(ldo[0].desc.min_dropout_uV == (i < 7 ? 225000 : (int)nodes[i].value));
        assert(ldo[1].desc.min_dropout_uV == 225000);
    }
    assert(1200000 + ldo[0].desc.min_dropout_uV <= 1360000);
    assert(1056000 + ldo[1].desc.min_dropout_uV <= 1360000);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'pm8008'
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=stub + callback + test, text=True, check=True)
    subprocess.run([exe], check=True)
print('PM8008 per-LDO headroom, bounds, defaults and malformed DT inputs OK')
