#!/usr/bin/env python3
"""Make focaltech_test_ft8206.c from the upstream FT8201AB/FT8203 incell test
(Samsung SM-X210 tree, supported_ic/focaltech_test_ft8203.c), adding what the
stock focaltech_fts.ko does around the test: switch the stylus scan off
(reg 0x14 = 1) before the items and back on (reg 0x14 = 2) after them.
FT8206 compatible type 0x2A, as in the stock test_func_ft8206.

usage: fts_mk_ft8206_test.py <focaltech_test_ft8203.c> <out dir>
"""
import os, re, sys

src, out = sys.argv[1], sys.argv[2]
t = open(src, encoding="utf-8", errors="surrogateescape").read()
t = t.replace('#include "../focaltech_test.h"', '#include "focaltech_test.h"')
t = t.replace("ft8201ab", "ft8206").replace("FT8201AB", "FT8206")
t, n = re.subn(r"\.ctype = \{[^}]*\},", ".ctype = {0x2A},", t)
assert n == 1, "ctype"

stylus = r'''
/* reg 0x14: 1 - stylus scan off, 2 - stylus scan on */
static int ft8206_stylus_check_mode(bool enable)
{
    int ret = 0;
    u8 cmd[2] = { 0x14, enable ? 2 : 1 };
    u8 reg = 0x14;
    u8 val = 0;

    ret = enter_factory_mode();
    if (ret < 0) {
        FTS_TEST_SAVE_ERR("enter factory mode fail,ret=%d\n", ret);
        return ret;
    }

    while (1) {
        ret = fts_write(cmd, 2);
        if (ret < 0) {
            FTS_TEST_SAVE_ERR("write %d to 0x14 fail\n", cmd[1]);
            continue;
        }
        ret = fts_read(&reg, 1, &val, 1);
        if (ret < 0) {
            FTS_TEST_SAVE_ERR("read reg 0x14 fail\n");
            continue;
        }
        if (val != cmd[1])
            continue;
        ret = wait_state_update(0);
        if (ret < 0) {
            FTS_TEST_SAVE_ERR("wait state update fail\n");
            continue;
        }
        break;
    }
    return 0;
}

static int start_test_ft8206(void)
'''
t, n = re.subn(r"\nstatic int start_test_ft8206\(void\)\n", lambda m: stylus, t)
assert n == 1, "start_test"

t, n = re.subn(r"(    if \(!tdata \|\| !tdata->buffer\) \{\n        FTS_TEST_ERROR\(\"tdata is null\"\);\n        return -EINVAL;\n    \}\n)",
               r"""\1
    if (ft8206_stylus_check_mode(false) < 0) {
        FTS_TEST_ERROR("ft8206_stylus_check_mode fail\\n");
        return -EINVAL;
    }
""", t)
assert n == 1, "tdata check"
t, n = re.subn(r"(\n    return test_result;\n\}\n\nstruct test_funcs test_func_ft8206)",
               r"""\n    if (ft8206_stylus_check_mode(true) < 0) {
        FTS_TEST_ERROR("ft8206_stylus_check_mode fail\\n");
        return -EINVAL;
    }
\1""", t)
assert n == 1, "tail"
open(os.path.join(out, "focaltech_test_ft8206.c"), "w", encoding="utf-8",
     errors="surrogateescape").write(t)

# drop the Samsung SM-X210 (P86801AA1) open/short export and result tweak
p = os.path.join(out, "focaltech_test.c")
s = open(p, encoding="utf-8", errors="surrogateescape").read()
s, n = re.subn(r"//\+P86801AA1 [^\n]*20230425[^\n]*\nint fts_ft8203_open_short_test.*?//-P86801AA1 [^\n]*\n",
               "", s, flags=re.S)
assert n == 1, "samsung open short"
s, n = re.subn(r"//\+P86801AA1 [^\n]*20230427[^\n]*\n    if \(fts_ftest->result == TEST_RESULT_FAIL\) \{\n        ret = -ENOMEM;\n    \}\n//-P86801AA1 [^\n]*\n",
               "", s)
assert n == 1, "samsung result"
open(p, "w", encoding="utf-8", errors="surrogateescape").write(s)

# register it in the test framework
for f, a, b in (("focaltech_test.c", "&test_func_ft8201ab,", "&test_func_ft8206,"),
                ("focaltech_test.h", "extern struct test_funcs test_func_ft8201ab;",
                 "extern struct test_funcs test_func_ft8206;")):
    p = os.path.join(out, f)
    s = open(p, encoding="utf-8", errors="surrogateescape").read()
    assert s.count(a) == 1, (f, a)
    open(p, "w", encoding="utf-8", errors="surrogateescape").write(s.replace(a, b))
print("wrote focaltech_test_ft8206.c")
