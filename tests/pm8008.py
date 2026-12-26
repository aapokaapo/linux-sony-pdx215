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

# Include unchanged context as the closing brace may be shared with a hunk.
source = '\n'.join(line[1:] for line in patch.read_text().splitlines()
                   if line.startswith((' ', '+')))
start = source.index('static bool pm8008_regulators_only')
guard = source[start:source.index('\n}', start) + 2]
assert 'if (!client->irq && !pm8008_regulators_only(dev->of_node))' in source
assert '&pm8008_cells[PM8008_CELL_REGULATOR],' in source
stub = r'''
#include <assert.h>
#include <stdbool.h>
#include <string.h>
struct device_node { const char *prop; bool available; };
static int refs;
static bool of_property_present(struct device_node *np, const char *name)
{
    return !strcmp(np->prop, name);
}
static struct device_node *of_get_available_child_by_name(struct device_node *np,
                                                          const char *name)
{
    assert(!strcmp(name, "regulators"));
    if (!np->available)
        return NULL;
    refs++;
    return np;
}
static void of_node_put(struct device_node *np) { assert(np); refs--; }
'''
test = r'''
int main(void)
{
    struct device_node np = {"", false};
    const char *blocked[] = {"interrupts", "interrupts-extended",
                             "interrupt-controller", "#thermal-sensor-cells",
                             "gpio-controller"};
    assert(!pm8008_regulators_only(NULL));
    assert(!pm8008_regulators_only(&np));
    np.available = true;
    assert(pm8008_regulators_only(&np));
    for (unsigned i = 0; i < sizeof(blocked)/sizeof(blocked[0]); ++i) {
        np.prop = blocked[i];
        assert(!pm8008_regulators_only(&np));
    }
    assert(refs == 0);
}
'''
with tempfile.TemporaryDirectory() as tmp:
    exe = Path(tmp) / 'irq'
    subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-x', 'c', '-', '-o', exe],
                   input=stub + guard + test, text=True, check=True)
    subprocess.run([exe], check=True)
print('PM8008 regulator-only mode rejects unresolved interrupts and IRQ users')
