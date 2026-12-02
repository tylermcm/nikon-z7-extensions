"""Wide-L size in the LCD module: offline audit (MIT).

Fixture: the AF-buttons audit's pre-capture fixture (audit_z7_lcd_af_buttons.
AfAware) on the installed host, with Nikon's RAM page 0xA2360000 mapped.
Bank A (0xA23685BC) and the live block (0xA2367D94) are filled the way
Nikon's loader 0x1016D816 and live copy 0x10167FD6 fill them, from the
host's own ROM table; bank B gets a marker. Then, through the module's real
menu handlers and resident worker:
 - the AF-area buttons page shows Wide-L size (Nikon, Small, Large, Wide,
   Tall) above Back; Back still returns to Extras;
 - for every preset the nine Wide-L rows of bank A and of the live block
   equal tools/z7_af_geometry.custom_rows() exactly, satisfy Nikon's row
   rule (x1-x0 == (nX-1)*stepX + boxW, same in y) with no slack, and every
   other byte of both blocks and of bank B is unchanged;
 - Nikon restores the ROM bytes exactly;
 - nothing is written before Nikon has loaded bank A; the live rows are left
   alone while the live header is not bank A's (movie bank B);
 - a row holding values the module did not write is never overwritten;
 - a Nikon re-copy of bank A to the live block carries the chosen size;
 - the choice is saved to A:\\Z7WAF.DAT only after a change, restored and
   re-applied at power-on, and a corrupt file means Nikon;
 - a firmware mismatch (code literal or ROM rows) leaves everything off.
No camera, no card. Whether the AF engine evaluates the resized box is not
something this fixture can show.
"""
import argparse,hashlib,json,struct,sys
from pathlib import Path
import audit_z7_lcd_af_buttons as afb
from audit_z7_lcd_af_buttons import AfAware
from audit_z7_lcd_shutter_sound import WAV
import audit_z7_lcd_shutter_sound as shutter
from audit_z7_lcd_grid_persistence import NEW,OBJECT,v3record
from audit_z7_settings_files import PATHS
from build_z7_module_host import STATE
from prepare_flash_review import require_private_output
import z7_af_geometry as G

WAF='A:'+chr(92)+'Z7WAF.DAT'
PAGE=0xa2360000


def record(preset):
    check=(0x46415737^(1<<8)^((preset*0x9e3779b1)&0xffffffff)^0x3c3c3c3c)&0xffffffff
    return struct.pack('<4I',0x46415737,1,preset,check)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('host','module','output'):p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output)
    h=json.loads((a.host/'module-host.emulator.json').read_text());raw=(a.host/'module-host.emulator.main.bin').read_bytes()
    m=json.loads((a.module/'module.json').read_text());packet=(a.module/'Z7APP.BIN').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==h['main_payload_sha256'] and hashlib.sha256(packet).hexdigest()==m['module_sha256']
    assert m['configuration'].get('wide_area') and m['configuration'].get('precap')
    symbols=m['symbols'];checks=[]
    def check(name,ok):
        assert ok,name
        checks.append(name)
    rom=lambda addr,n:raw[addr-G.BASE:addr-G.BASE+n]
    rows=G.rom_rows(raw);header_a=rom(G.SOURCE+4,G.HEADER);header_b=rom(G.SOURCE+0x82C,G.HEADER)
    bank_a=header_a+G.pack(rows)
    AfAware.refuse_large=True;AfAware.extra_prefixes=('A:'+chr(92)+'Z7P',WAF)
    journal={NEW[0]:v3record((3,15,1,0,5,0,127,7,0,127,4),0)}
    clip=shutter.wav([((i*37)%20000)-10000 for i in range(480)])

    def load(files=None,patch=None,bank=True,live='a'):
        AfAware.sound_files={WAV:clip,**(files or {})}
        f=AfAware(raw,h,packet,dict(journal));f.file_paths=PATHS+NEW
        try:f.u.mem_map(PAGE,0x10000)
        except Exception:pass
        if bank:put_bank(f)
        f.u.mem_write(G.BANK_B,b'\xb5'*(G.HEADER+G.ROWS*G.ROW))      # marker
        if live=='a' and bank:f.u.mem_write(G.LIVE,bank_a)
        if live=='b':f.u.mem_write(G.LIVE,header_b+b'\0'*(G.ROWS*G.ROW))
        if patch:f.u.mem_write(patch,bytes(4))
        assert f.call(h['symbols']['z7_module_load_once'],STATE)==8
        f.base=f.words()[12];f.setword(40,8);f.write(f.base+symbols['sm_lcd_rows_ready'],1);return f
    def put_bank(f):f.u.mem_write(G.BANK_A,bank_a)
    def block(f,addr):return bytes(f.u.mem_read(addr,G.HEADER+G.ROWS*G.ROW))
    def block_rows(f,addr):
        d=block(f,addr)[G.HEADER:];return [struct.unpack('<14H',d[i*28:(i+1)*28]) for i in range(G.ROWS)]
    def word(f,n):return f.read(f.base+symbols[n])
    def labels(f):
        f.menu_labels.clear();f.call(f.base+symbols['sm_render'],OBJECT);return dict(f.menu_labels)
    def press(f,row):
        f.u.mem_write(OBJECT+22,struct.pack('<2H',row,0));f.call(f.base+symbols['sm_activate'])
    def back(f):f.call(f.base+symbols['sm_back_event'])
    def ticks(f,n=1):
        for _ in range(n):f.call(h['symbols']['z7_module_worker_tick'])
    def expect(preset):return G.pack(G.custom_rows(rows,preset))

    f=load()
    check('loads-ready-nikon',word(f,'z7_wa_ready')==1 and word(f,'z7_wa_preset')==0 and word(f,'z7_wa_loaded')==0)
    ticks(f,3)
    check('nikon-preset-writes-nothing',block(f,G.BANK_A)==bank_a and block(f,G.LIVE)==bank_a and word(f,'z7_wa_writes')==0)
    press(f,6);press(f,5);lab=labels(f)
    check('af-page-has-wide-l-row',word(f,'z7_settings_view')==6 and
          [lab.get(231+i) for i in range(7)]==['Fn1 button','Fn2 button','AF-ON button','Sub-selector center','Movie-record button','Wide-L size','Back'] and
          lab.get(243)=='Nikon')
    marker=block(f,G.BANK_B)
    for preset in range(1,len(G.PRESETS)):
        press(f,5);check(f'menu-steps-to-{G.PRESET_NAMES[preset]}',labels(f).get(243)==G.PRESET_NAMES[preset] and word(f,'z7_wa_preset')==preset)
        ticks(f)
        want=header_a+expect(preset)
        check(f'{G.PRESET_NAMES[preset]}-bank-a-exact',block(f,G.BANK_A)==want)
        check(f'{G.PRESET_NAMES[preset]}-live-exact',block(f,G.LIVE)==want)
        wl=block_rows(f,G.BANK_A)[G.WIDE_L*G.GROUP:(G.WIDE_L+1)*G.GROUP]
        check(f'{G.PRESET_NAMES[preset]}-rows-follow-nikon-rule',all(G.slack(r)==(0,0) for r in wl if any(r)))
        check(f'{G.PRESET_NAMES[preset]}-rows-pass-nikon-check',all(G.nikon_accepts(r) for r in wl if any(r)))
        check(f'{G.PRESET_NAMES[preset]}-boxes-scaled',all(r[4]!=n[4] or r[5]!=n[5] for r,n in zip(wl,rows[36:45]) if any(n)))
        check(f'{G.PRESET_NAMES[preset]}-bank-b-untouched',block(f,G.BANK_B)==marker)
    press(f,5);ticks(f)
    check('nikon-restores-rom-bytes',labels(f).get(243)=='Nikon' and block(f,G.BANK_A)==bank_a and block(f,G.LIVE)==bank_a)
    press(f,6);check('back-row-returns-extras',word(f,'z7_settings_view')==5)
    back(f);check('back-to-root',word(f,'z7_settings_view')==0)
    # Save after a change only.
    press(f,6);press(f,5);press(f,5);press(f,5)      # Large
    check('nothing-saved-yet',WAF not in f.sound_files)
    ticks(f,5);check('saved-after-change',f.sound_files.get(WAF)==record(2))
    n=len([e for e in f.sound_events if e[0]=='create' and e[1]==WAF]);ticks(f,6)
    check('no-rewrite-without-change',len([e for e in f.sound_events if e[0]=='create' and e[1]==WAF])==n)
    # Nikon re-copies bank A into the live block: the chosen size goes with it.
    f.u.mem_write(G.LIVE,block(f,G.BANK_A));ticks(f)
    check('nikon-recopy-carries-size',block(f,G.LIVE)==header_a+expect(2))
    # A row the module did not write is left alone.
    foreign=struct.pack('<14H',*([1234]*14));addr=G.BANK_A+G.HEADER+(G.WIDE_L*G.GROUP+3)*G.ROW
    f.u.mem_write(addr,foreign);k=word(f,'z7_wa_foreign');press(f,5);ticks(f)   # -> Wide
    check('foreign-row-left-alone',bytes(f.u.mem_read(addr,28))==foreign and word(f,'z7_wa_foreign')>k)
    rest=block_rows(f,G.BANK_A);want=G.custom_rows(rows,3)
    check('other-rows-still-applied',all(rest[i]==want[i] for i in range(G.ROWS) if i!=G.WIDE_L*G.GROUP+3))
    # Power-on: restore and re-apply; the bank is applied only once Nikon has loaded it.
    g=load({WAF:record(2)},bank=False,live=None)
    check('reload-restores-choice',word(g,'z7_wa_preset')==2 and word(g,'z7_wa_loaded')==1)
    ticks(g,2);check('waits-for-nikon-bank',not any(block(g,G.BANK_A)) and word(g,'z7_wa_writes')==0)
    put_bank(g);g.u.mem_write(G.LIVE,bank_a);ticks(g)
    check('applies-after-nikon-load',block(g,G.BANK_A)==header_a+expect(2) and block(g,G.LIVE)==header_a+expect(2))
    # Movie bank B in the live block: only bank A changes.
    g=load({WAF:record(4)},live='b');live_before=block(g,G.LIVE);ticks(g)
    check('live-bank-b-untouched',block(g,G.LIVE)==live_before and block(g,G.BANK_A)==header_a+expect(4))
    bad=bytearray(record(2));bad[12]^=1
    g=load({WAF:bytes(bad)});ticks(g)
    check('corrupt-file-means-nikon',word(g,'z7_wa_preset')==0 and word(g,'z7_wa_loaded')==2 and block(g,G.BANK_A)==bank_a)
    for name,patch in (('code-literal',0x1016dbf8),('rom-rows',G.ROWS_A+G.WIDE_L*G.GROUP*G.ROW+8)):
        g=load({WAF:record(2)},patch=patch);ticks(g,3)
        press(g,6);press(g,5);lab=labels(g)
        check(f'mismatch-{name}-off',word(g,'z7_wa_ready')==0 and lab.get(243)=='--' and block(g,G.BANK_A)==bank_a and word(g,'z7_wa_writes')==0)
    report=dict(passed=True,count=len(checks),checks=checks,module_sha256=m['module_sha256'],host_main_sha256=h['main_payload_sha256'],
                presets=dict(zip(G.PRESET_NAMES,G.PRESETS)),camera_access=False,scope=__doc__)
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps(dict(passed=True,checks=len(checks))))


if __name__=='__main__':main()
