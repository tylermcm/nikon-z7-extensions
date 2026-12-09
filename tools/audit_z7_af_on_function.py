"""Custom AF-ON function (Custom Setting f9) audit: press, hold and release (MIT).

Runs the compiled f9 code in unicorn on original Z7 C 3.80 MAIN, with RAM
.data copied from MAIN's ROM image, the way audit_splash_image.NativePNG does.
Two modules are checked:

 - the card module built with --af-on-function (its own Z7APP.BIN): the
   input dispatcher z7_pn_input_dispatch with Nikon's AF-ON slots 4 and 5, and
   z7_afo_down/up/service/restore/publish as compiled there;
 - an audit build of the same header (plugins/af_on_function_module.c), built
   here, which also exposes the GUI poll and the Z7AFO.DAT worker that the
   card module inlines.

Supplied boundaries, each recorded: Nikon's property get (0x104065A4) and set
(0x104065B0) over a property table, the photo/movie query (0x1015BA56), the GUI
page count (0x10406238), the center-point command (0x103EAE66), the event-flag
set (0x1017088C), Nikon's input forward (0x1005F756), Nikon's clock
(0x101F50CC, for the card line's input log) and the card file calls.
In the card module the trap log (z7_tl_record) and trap fire's input step
(z7_tf_input), which share the dispatcher, return at once. Everything else
runs as compiled. The stock words f9 relies on are checked on
exact stock MAIN and on the module host's MAIN. No camera, no card, no file.
"""
import argparse, hashlib, json, struct, sys
from pathlib import Path
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3
from audit_splash_image import NativePNG, STOCK_SHA, BASE
from build_z7_module import ROOT, build
from build_z7_module_host import ZIG
from prepare_flash_review import require_private_output

MOD = 0x52000000
GET, SET, PAGES, MODE, CENTER, EVENT_SET, NATIVE = (0x104065a4, 0x104065b0, 0x10406238, 0x1015ba56,
                                                   0x103eae66, 0x1017088c, 0x1005f756)
OPEN, INVALIDATE, READ, CLOSE, CLEAN, CREATE, WRITE = (0x1027bfa2, 0x101e9f76, 0x1027c018, 0x1027bfcc,
                                                      0x101e9f38, 0x1027c0da, 0x1027c048)
CLOCK = 0x101f50cc          # Nikon's clock; the card line's trap log stamps input slots with it
CALLBACKS, EVENTS, HELD = 0xa238c140, 0xa238c188, 0xa18b89e8
SW0, SW1, SW2, AF_ON_BIT = 0xa1f90aa4, 0xa1f90ab8, 0xa1f90acc, 0x200000
DOWN_NATIVE, UP_NATIVE, DRAIN = 0x100609c7, 0x100609b7, 0x1005f78d
FOCUS, MOVIE_FOCUS, AREA, F2, G2 = 0x567, 0xb29, 0x568, 0x1050, 0x107d
AF_S, AF_C, MF = 1, 2, 0
PINPOINT, SINGLE, DYNAMIC, WIDE_S, WIDE_L, AUTO = 0, 1, 2, 3, 4, 6
OFF_MODE, AFC_MODE, CENTER_MODE = 0, 1, 2
WHY = dict(applied=0, off=1, not_ready=2, owed=3, slot=4, page=5, mode=6, role=7, focus=8, area=9, set=10, movie=11)
MAGIC = 0x4f41375a


def check_value(s):
    return (MAGIC ^ (1 << 8) ^ (s * 0x9e3779b1)) & 0xffffffff


class Fixture(NativePNG):
    def __init__(self, raw, packet, symbols):
        super().__init__(raw)
        magic, abi, target, size, image_len, bss, entry, nrel = struct.unpack_from('<4s7I', packet)
        image = bytearray(packet[64:64 + image_len])
        for k in range(nrel):
            off = struct.unpack_from('<I', packet, 64 + image_len + 4 * k)[0]
            struct.pack_into('<I', image, off, struct.unpack_from('<I', image, off)[0] + MOD)
        self.u.mem_map(MOD, (image_len + bss + 0xffff) & ~0xffff)
        self.u.mem_write(MOD, bytes(image))
        self.u.mem_map(0xa1f90000, 0x1000)
        self.u.mem_map(0xa2380000, 0x10000)
        self.sym = symbols
        self.props = {FOCUS: AF_S, MOVIE_FOCUS: AF_S, AREA: WIDE_S, F2: 8, G2: 8}
        self.refuse = set()      # property keys whose set returns 0
        self.movie = self.pages = self.clock = 0
        self.log = []
        self.file = None         # bytes Z7AFO.DAT holds, or None for no file
        self.written = []
        self.write_fails = 0
        self.stubs = {}          # module function offset -> return value
        self.setw(CALLBACKS + 16, DOWN_NATIVE)
        self.setw(CALLBACKS + 20, UP_NATIVE)
        self.setw(CALLBACKS + 56, DRAIN)

    def a(self, name):
        return MOD + (self.sym[name] & ~1)

    def setw(self, a, v):
        self.u.mem_write(a, struct.pack('<I', v & 0xffffffff))

    def word(self, a):
        return struct.unpack('<I', bytes(self.u.mem_read(a, 4)))[0]

    def cstring(self, a):
        return bytes(self.u.mem_read(a, 64)).split(bytes(1), 1)[0].decode('ascii')

    def g(self, name):
        return self.word(self.a(name))

    def s(self, name, v):
        self.setw(self.a(name), v)

    def run(self, name, *args):
        return self.call(self.a(name) | 1, *args)

    def sets(self):
        return [e[1:] for e in self.log if e[0] == 'set']

    def kinds(self, kind):
        return [e[1:] for e in self.log if e[0] == kind]

    def hook(self, u, address, size, context):
        r = lambda n: u.reg_read((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3)[n])
        if address == GET:
            self.ret(self.props.get(r(0) & 0xffff, 0))
        elif address == SET:
            key, value = r(0) & 0xffff, r(1)
            self.log.append(('set', key, value))
            if key in self.refuse:
                self.ret(0)
            else:
                self.props[key] = value
                self.ret(1)
        elif address == PAGES:
            self.ret(self.pages)
        elif address == MODE:
            self.log.append(('mode-query', r(0)))
            self.ret(self.movie)
        elif address == CENTER:
            self.log.append(('center',))
            self.ret(0)
        elif address == EVENT_SET:
            self.log.append(('event', r(0), r(1)))
            self.ret(0)
        elif address == NATIVE:
            self.log.append(('native', r(0)))
            self.ret(0)
        elif address == CLOCK:
            self.clock += 10
            u.mem_write(r(0), struct.pack('<2I', 0, self.clock))
            self.ret(0)
        elif address == OPEN:
            self.log.append(('open', self.cstring(r(0))))
            self.ret(7 if self.file is not None else 0x80000010)
        elif address in (INVALIDATE, CLEAN):
            self.ret(0)
        elif address == READ:
            data = self.file or b''
            count = min(len(data), r(2))
            u.mem_write(r(1), data[:count])
            self.setw(r(3), count)
            self.ret(0)
        elif address == CLOSE:
            self.ret(0)
        elif address == CREATE:
            self.log.append(('create', self.cstring(r(0))))
            self.ret(9)
        elif address == WRITE:
            data = bytes(u.mem_read(r(1), r(2)))
            if self.write_fails:
                self.write_fails -= 1
                self.setw(r(3), 0)
                self.ret(0x80000041)
            else:
                self.written.append(data)
                self.setw(r(3), len(data))
                self.ret(0)
        elif address in self.stubs:
            self.log.append(('stub', address))
            self.ret(self.stubs[address])
        else:
            super().hook(u, address, size, context)


def audit(stock, host_main, full_packet, full_meta, test_packet, test_meta):
    checks = []

    def check(name, ok):
        if not ok:
            raise AssertionError(name)
        checks.append(name)

    check('exact-stock-main', hashlib.sha256(stock).hexdigest() == STOCK_SHA)
    full_sym, test_sym = full_meta['symbols'], test_meta['symbols']

    # 1. Fingerprints: every stock word matches on stock MAIN and the host's MAIN.
    for label, raw in (('stock', stock), ('host', host_main)):
        f = Fixture(raw, test_packet, test_sym)
        check(f'fingerprints-match-{label}-main', f.run('z7_afo_test_matches') == 0)
    entries = len(test_meta['stock_entries'])
    f = Fixture(host_main, test_packet, test_sym)
    for i, (address, value) in enumerate(test_meta['stock_entries']):
        f.setw(address, value ^ 0x10000)
        f.run('z7_afo_test_publish', 1, 0)
        ok = f.g('z7_afo_status') == 1 + i and f.g('z7_afo_ready') == 0
        f.setw(address, value)
        check(f'patched-stock-word-{address:#x}-stays-off', ok)
    for t, table in enumerate((0xa18160fc, 0xa1816354)):
        for j in range(3):
            old = f.word(table + 4 * j)
            f.setw(table + 4 * j, old ^ 1)
            f.run('z7_afo_test_publish', 1, 0)
            ok = f.g('z7_afo_status') == 0x100 + t and f.g('z7_afo_ready') == 0
            f.setw(table + 4 * j, old)
            check(f'patched-role-table-{t}-word-{j}-stays-off', ok)
    f.run('z7_afo_test_publish', 0, 0)
    check('input-not-ready-stays-off', f.g('z7_afo_status') == 0x200 and f.g('z7_afo_ready') == 0)
    f.run('z7_afo_test_publish', 1, 0xffffffff)
    check('row-not-published-stays-off', f.g('z7_afo_status') == 0x300 and f.g('z7_afo_ready') == 0)
    f.run('z7_afo_test_publish', 1, 0)
    check('all-bound-publishes', f.g('z7_afo_status') == 0 and f.g('z7_afo_ready') == 1)

    # The card module: same publish, then the AF-ON edges through its dispatcher.
    def card(mode, props=None):
        c = Fixture(host_main, full_packet, full_sym)
        # The card line's trap log and trap fire also run in this dispatcher;
        # they are not f9 and have their own audits, so they return at once here.
        c.stubs[c.a('z7_tf_input')] = 0
        c.stubs[c.a('z7_tl_record')] = 0
        c.s('z7_afo_menu', 0)
        c.run('z7_afo_publish', 1)
        c.s('z7_afo_mode', mode)
        c.props.update(props or {})
        return c

    def dispatch(c, flags, held):
        c.setw(HELD, held)
        c.run('z7_pn_input_dispatch', flags)

    c = card(OFF_MODE)
    check('card-publishes', c.g('z7_afo_status') == 0 and c.g('z7_afo_ready') == 1)
    dispatch(c, 1 << 4, 1)
    dispatch(c, 1 << 5, 0)
    check('card-off-forwards-only', c.sets() == [] and c.kinds('native') == [(0x10,), (0x20,)] and
          c.g('z7_afo_why') == WHY['off'] and c.g('z7_afo_downs') == 1 and c.g('z7_afo_ups') == 1)

    c = card(AFC_MODE)
    dispatch(c, 1 << 4, 1)
    order = [e[0] for e in c.log if e[0] in ('set', 'native')]
    check('card-af-c-set-before-native-down', order == ['set', 'native'] and c.sets() == [(FOCUS, AF_C)] and
          c.kinds('native') == [(0x10,)] and c.props[FOCUS] == AF_C and c.g('z7_afo_why') == 0)
    dispatch(c, 0, 1)  # a later dispatch while held: nothing given back yet
    check('card-af-c-held', c.props[FOCUS] == AF_C and len(c.sets()) == 1)
    dispatch(c, 1 << 5, 0)
    order = [e[0] for e in c.log if e[0] in ('set', 'native')]
    check('card-af-c-restore-before-native-up', order == ['set', 'native', 'set', 'native'] and
          c.sets() == [(FOCUS, AF_C), (FOCUS, AF_S)] and c.props[FOCUS] == AF_S and
          c.kinds('native') == [(0x10,), (0x20,)] and c.g('z7_afo_focus_prop') == 0)

    c = card(AFC_MODE)
    dispatch(c, (1 << 4) | (1 << 5), 0)   # press and release in one queue drain
    check('card-press-and-release-in-one-drain', c.sets() == [(FOCUS, AF_C), (FOCUS, AF_S)] and
          c.kinds('native') == [(0x10,), (0x20,)] and c.props[FOCUS] == AF_S)

    c = card(CENTER_MODE, {AREA: AUTO})
    dispatch(c, 1 << 4, 1)
    check('card-center-press', c.sets() == [(AREA, PINPOINT)] and c.kinds('center') == [()] and
          c.g('z7_afo_lock') == 1 and c.log.index(('center',)) < c.log.index(('native', 0x10)))
    dispatch(c, 1 << 5, 0)
    check('card-center-release', c.sets() == [(AREA, PINPOINT), (AREA, AUTO)] and c.props[AREA] == AUTO and
          c.g('z7_afo_lock') == 0 and c.g('z7_afo_area_applied') == 0)

    c = card(AFC_MODE)
    c.setw(CALLBACKS + 16, 0x10062a53)   # slot 4 serving another handler
    dispatch(c, 1 << 4, 1)
    check('card-slot-not-af-on', c.sets() == [] and c.g('z7_afo_why') == WHY['slot'] and c.kinds('native') == [(0x10,)])

    # 2. The same header, every case, in the audit build.
    def t(mode, props=None):
        x = Fixture(host_main, test_packet, test_sym)
        x.run('z7_afo_test_publish', 1, 0)
        x.s('z7_afo_mode', mode)
        x.props.update(props or {})
        return x

    def press(x, held=1):
        x.setw(HELD, held)
        x.run('z7_afo_down')

    def release(x):
        x.setw(HELD, 0)
        x.run('z7_afo_up')

    def service(x, held):
        x.setw(HELD, held)
        x.run('z7_afo_service')

    def gui(x, sw0=0, sw1=0, sw2=0, held=None):
        if held is not None:
            x.setw(HELD, held)
        x.setw(SW0, sw0); x.setw(SW1, sw1); x.setw(SW2, sw2)
        x.run('z7_afo_test_gui')

    # OFF and the refusals
    x = t(OFF_MODE); press(x); release(x)
    check('off-does-nothing', x.sets() == [] and x.kinds('center') == [] and x.g('z7_afo_why') == WHY['off'])
    x = t(3); press(x)
    check('unknown-mode-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['off'])
    x = t(AFC_MODE); x.run('z7_afo_test_publish', 0, 0); x.s('z7_afo_mode', AFC_MODE); press(x)
    check('not-ready-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['not_ready'])
    x = t(AFC_MODE); x.s('z7_afo_menu', 0xffffffff); press(x)
    check('row-gone-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['not_ready'])
    x = t(AFC_MODE); x.pages = 1; press(x)
    check('page-open-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['page'])
    x = t(AFC_MODE); x.setw(CALLBACKS + 16, 0); press(x)
    check('slot-4-not-af-on-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['slot'])
    x = t(AFC_MODE); x.movie = 2; press(x)
    check('unknown-photo-movie-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['mode'])
    for role in (0x00, 0x01, 0x04, 0x09, 0x0b):
        x = t(AFC_MODE, {F2: role}); press(x)
        check(f'photo-f2-role-{role:#x}-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['role'])
    x = t(AFC_MODE, {F2: 0, G2: 8}); press(x)
    check('photo-reads-f2-not-g2', x.sets() == [] and x.g('z7_afo_why') == WHY['role'])
    x = t(AFC_MODE, {F2: 8, G2: 0}); x.movie = 1; press(x)
    check('movie-reads-g2-not-f2', x.sets() == [] and x.g('z7_afo_why') == WHY['role'] and
          x.kinds('mode-query') == [(0x138d,)])

    # AF-S to AF-C
    x = t(AFC_MODE); press(x)
    check('af-c-press-photo', x.sets() == [(FOCUS, AF_C)] and x.g('z7_afo_focus_prop') == FOCUS and
          x.g('z7_afo_why') == 0 and x.kinds('center') == [])
    service(x, 1); gui(x, held=1)
    check('af-c-hold-keeps-af-c', x.sets() == [(FOCUS, AF_C)] and x.props[FOCUS] == AF_C)
    release(x)
    check('af-c-release-photo', x.sets() == [(FOCUS, AF_C), (FOCUS, AF_S)] and x.props[FOCUS] == AF_S and
          x.g('z7_afo_focus_prop') == 0 and x.g('z7_afo_restored') == 1)
    x = t(AFC_MODE, {FOCUS: AF_C}); x.movie = 1; press(x)
    check('af-c-press-movie', x.sets() == [(MOVIE_FOCUS, AF_C)] and x.props[FOCUS] == AF_C)
    release(x)
    check('af-c-release-movie', x.sets() == [(MOVIE_FOCUS, AF_C), (MOVIE_FOCUS, AF_S)] and x.props[MOVIE_FOCUS] == AF_S)
    for focus in (AF_C, MF, 3):
        x = t(AFC_MODE, {FOCUS: focus}); press(x); release(x)
        check(f'af-c-focus-{focus}-left-alone', x.sets() == [] and x.g('z7_afo_why') == WHY['focus'])
    x = t(AFC_MODE); press(x); x.props[FOCUS] = MF; release(x)
    check('af-c-user-changed-focus-kept', x.sets() == [(FOCUS, AF_C)] and x.props[FOCUS] == MF and
          x.g('z7_afo_focus_prop') == 0)
    x = t(AFC_MODE); x.refuse = {FOCUS}; press(x)
    check('af-c-set-refused-owes-nothing', x.g('z7_afo_why') == WHY['set'] and x.g('z7_afo_focus_prop') == 0)
    x = t(AFC_MODE); press(x); x.refuse = {FOCUS}; release(x)
    check('af-c-restore-refused-stays-owed', x.g('z7_afo_focus_prop') == FOCUS and x.props[FOCUS] == AF_C)
    press(x)
    check('owed-press-does-nothing', x.g('z7_afo_why') == WHY['owed'] and x.sets().count((FOCUS, AF_C)) == 1)
    events = len(x.kinds('event'))
    gui(x, held=0); gui(x); check('owed-two-updates-no-wake', len(x.kinds('event')) == events)
    gui(x); check('owed-third-update-wakes', x.kinds('event')[events:] == [(EVENTS, 0x4000)])
    x.refuse = set(); service(x, 1)
    check('owed-not-retried-while-held', x.props[FOCUS] == AF_C)
    service(x, 0)
    check('owed-retried-on-service', x.props[FOCUS] == AF_S and x.g('z7_afo_focus_prop') == 0)
    x.s('z7_afo_mode', OFF_MODE); x.props[FOCUS] = AF_S; press(x); release(x)
    check('off-after-use', x.g('z7_afo_why') == WHY['off'] and x.props[FOCUS] == AF_S)

    # Center point
    for focus, area, target in ((AF_S, WIDE_S, PINPOINT), (AF_S, AUTO, PINPOINT), (AF_S, SINGLE, PINPOINT),
                                (AF_C, DYNAMIC, SINGLE), (AF_C, WIDE_L, SINGLE), (AF_C, AUTO, SINGLE)):
        x = t(CENTER_MODE, {FOCUS: focus, AREA: area}); press(x)
        ok = (x.sets() == [(AREA, target)] and x.kinds('center') == [()] and x.g('z7_afo_lock') == 1 and
              x.g('z7_afo_area_saved') == area and x.g('z7_afo_area_applied') == target + 1 and x.g('z7_afo_why') == 0)
        release(x)
        ok = ok and x.sets() == [(AREA, target), (AREA, area)] and x.props[AREA] == area and x.g('z7_afo_lock') == 0
        check(f'center-focus-{focus}-area-{area}-to-{target}-and-back', ok)
    for focus, target in ((AF_S, PINPOINT), (AF_C, SINGLE)):
        x = t(CENTER_MODE, {FOCUS: focus, AREA: target}); press(x)
        ok = x.sets() == [] and x.kinds('center') == [()] and x.g('z7_afo_lock') == 1
        release(x)
        check(f'center-already-{target}-centers-only', ok and x.sets() == [] and x.g('z7_afo_area_applied') == 0)
    x = t(CENTER_MODE, {AREA: WIDE_S}); x.setw(SW0, 0); gui(x); press(x)
    gui(x, sw0=AF_ON_BIT)     # the AF-ON bit itself is not a move
    check('center-af-on-bit-no-recenter', x.g('z7_afo_recenter') == 0 and x.kinds('event') == [])
    gui(x, sw0=AF_ON_BIT, sw1=0x40)
    check('center-move-requests-recenter', x.g('z7_afo_recenter') == 1 and x.kinds('event') == [(EVENTS, 0x4000)])
    service(x, 1)
    check('center-recentered', x.kinds('center') == [(), ()] and x.g('z7_afo_recenters') == 1 and x.g('z7_afo_recenter') == 0)
    gui(x, sw0=AF_ON_BIT, sw1=0x40)
    check('center-no-change-no-request', x.g('z7_afo_recenter') == 0)
    gui(x, sw0=AF_ON_BIT | 0x8, sw1=0x40); x.pages = 1; service(x, 1)
    check('center-page-open-not-recentered', x.kinds('center') == [(), ()] and x.g('z7_afo_recenter') == 0)
    x.pages = 0; gui(x, sw0=AF_ON_BIT, sw1=0x40, sw2=1); x.props[AREA] = SINGLE; service(x, 1)
    check('center-area-changed-not-recentered', x.kinds('center') == [(), ()])
    x.props[AREA] = PINPOINT; release(x)
    check('center-release-restores', x.sets() == [(AREA, PINPOINT), (AREA, WIDE_S)] and x.g('z7_afo_lock') == 0)
    gui(x, sw1=0x80)
    check('center-unlocked-move-ignored', x.g('z7_afo_recenter') == 0)
    x = t(CENTER_MODE, {AREA: WIDE_S}); press(x); x.props[AREA] = WIDE_L; release(x)
    check('center-user-changed-area-kept', x.props[AREA] == WIDE_L and x.sets() == [(AREA, PINPOINT)] and
          x.g('z7_afo_area_applied') == 0)
    x = t(CENTER_MODE, {FOCUS: AF_C, AREA: DYNAMIC}); press(x); x.props[FOCUS] = AF_S; release(x)
    check('center-saved-area-not-allowed-now', x.sets() == [(AREA, SINGLE)] and x.props[AREA] == SINGLE and
          x.g('z7_afo_area_applied') == 0)
    x = t(CENTER_MODE, {FOCUS: AF_S, AREA: AUTO}); press(x); x.props[FOCUS] = AF_C; release(x)
    check('center-restore-follows-focus-mode', x.props[AREA] == AUTO)
    x = t(CENTER_MODE, {AREA: 7}); press(x)
    check('center-unknown-area-does-nothing', x.sets() == [] and x.kinds('center') == [] and x.g('z7_afo_why') == WHY['area'])
    x = t(CENTER_MODE, {FOCUS: MF}); press(x)
    check('center-manual-focus-does-nothing', x.sets() == [] and x.g('z7_afo_why') == WHY['focus'])
    x = t(CENTER_MODE); x.movie = 1; press(x)
    check('center-movie-does-nothing', x.sets() == [] and x.kinds('center') == [] and x.g('z7_afo_why') == WHY['movie'])
    x = t(CENTER_MODE); x.refuse = {AREA}; press(x)
    check('center-set-refused', x.kinds('center') == [] and x.g('z7_afo_lock') == 0 and x.g('z7_afo_why') == WHY['set'])
    x = t(CENTER_MODE, {AREA: WIDE_S}); press(x); x.refuse = {AREA}; release(x)
    check('center-restore-refused-owed', x.g('z7_afo_area_applied') == PINPOINT + 1 and x.g('z7_afo_lock') == 0)
    gui(x, held=0); gui(x); gui(x)
    check('center-owed-wakes', x.kinds('event') == [(EVENTS, 0x4000)])
    x.refuse = set(); service(x, 0)
    check('center-owed-retried', x.props[AREA] == WIDE_S and x.g('z7_afo_area_applied') == 0)
    x = t(CENTER_MODE); press(x); x.setw(CALLBACKS + 56, 0); gui(x, sw1=0x40)
    check('wake-needs-nikon-drain-slot', x.kinds('event') == [] and x.g('z7_afo_recenter') == 1)
    x = t(CENTER_MODE); x.run('z7_afo_test_publish', 0, 0); gui(x, sw1=0x40)
    check('gui-idle-when-not-ready', x.kinds('event') == [] and x.g('z7_afo_recenter') == 0)

    # Z7AFO.DAT
    def record(value, magic=MAGIC, version=1, check_word=None):
        return struct.pack('<4I', magic, version, value, check_value(value) if check_word is None else check_word)
    for name, data, mode, loaded in (('no-file', None, 0, 2), ('af-c', record(1), 1, 1), ('center', record(2), 2, 1),
                                     ('off', record(0), 0, 1), ('bad-check', record(2, check_word=0), 0, 2),
                                     ('bad-magic', record(2, magic=0), 0, 2), ('bad-version', record(2, version=2), 0, 2),
                                     ('out-of-range', record(3), 0, 2), ('short', record(2)[:12], 0, 2)):
        x = Fixture(host_main, test_packet, test_sym); x.file = data
        x.run('z7_afo_test_worker')
        check(f'load-{name}', x.g('z7_afo_mode') == mode and x.kinds('open') == [('A:\\Z7AFO.DAT',)] and
              x.written == [])
    x = Fixture(host_main, test_packet, test_sym)
    x.run('z7_afo_test_worker'); x.s('z7_afo_mode', 2)
    for _ in range(3):
        x.run('z7_afo_test_worker')
    check('save-waits-for-two-quiet-ticks', x.written == [])
    x.run('z7_afo_test_worker')
    check('save-writes-record', x.written == [record(2)] and x.kinds('create') == [('A:\\Z7AFO.DAT',)] and
          x.g('z7_afo_saves') == 1)
    for _ in range(4):
        x.run('z7_afo_test_worker')
    check('saved-value-not-rewritten', len(x.written) == 1)
    x.s('z7_afo_mode', 1); x.write_fails = 1
    for _ in range(4):
        x.run('z7_afo_test_worker')
    check('save-error-counted', x.written == [record(2)] and x.g('z7_afo_errors') == 1)
    for _ in range(5):
        x.run('z7_afo_test_worker')
    check('save-error-backs-off-five-ticks', len(x.written) == 1)
    x.run('z7_afo_test_worker')
    check('save-retried', x.written == [record(2), record(1)] and x.g('z7_afo_saves') == 2)
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stock', type=Path, required=True, help='original Z7 C 3.80 MAIN (stock-main.bin)')
    p.add_argument('--host', type=Path, required=True, help='module host build folder (module-host.emulator.*)')
    p.add_argument('--module', type=Path, required=True, help='--af-on-function build folder')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    out = require_private_output(a.output)
    if out.exists():
        p.error('Choose a new private output directory')
    stock = a.stock.read_bytes()
    h = json.loads((a.host / 'module-host.emulator.json').read_text())
    host_main = (a.host / 'module-host.emulator.main.bin').read_bytes()
    assert hashlib.sha256(host_main).hexdigest() == h['main_payload_sha256']
    full_meta = json.loads((a.module / 'module.json').read_text())
    full_packet = (a.module / 'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(full_packet).hexdigest() == full_meta['module_sha256']
    source = ROOT / 'z7-native-modules/plugins/af_on_function_module.c'
    test_packet, test_meta = build(source, zig=ZIG.resolve())
    header = (ROOT / 'z7-native-modules/plugins/af_on_function.h').read_text()
    body = header[header.index('z7_afo_stock[][2] = {'):header.index('};', header.index('z7_afo_stock[][2] = {'))]
    import re
    names = dict(AFO_DOWN_NATIVE=DOWN_NATIVE, AFO_UP_NATIVE=UP_NATIVE)
    test_meta['stock_entries'] = [(int(x, 16), int(y, 16) if y.startswith('0x') else names[y])
                                  for x, y in re.findall(r'\{(0x[0-9a-f]+)u,\s*(0x[0-9a-f]+|AFO_[A-Z_]+)u?\}', body)]
    assert len(test_meta['stock_entries']) >= 50
    for address, value in test_meta['stock_entries']:
        assert struct.unpack_from('<I', stock, address - BASE)[0] == value, hex(address)
    checks = audit(stock, host_main, full_packet, full_meta, test_packet, test_meta)
    out.mkdir(parents=True)
    (out / 'Z7AFOTEST.BIN').write_bytes(test_packet)
    report = dict(passed=True, checks=checks, check_count=len(checks), stock_entries=len(test_meta['stock_entries']),
                  module_sha256=full_meta['module_sha256'], test_module_sha256=hashlib.sha256(test_packet).hexdigest(),
                  host_main_sha256=h['main_payload_sha256'], camera_access=False)
    (out / 'audit.json').write_text(json.dumps(report, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(dict(passed=True, checks=len(checks), stock_entries=len(test_meta['stock_entries']))))


if __name__ == '__main__':
    main()
