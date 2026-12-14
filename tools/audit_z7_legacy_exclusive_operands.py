"""MIT. Inventory legacy compiled exclusives and source-reviewed operand objects.

This is an exact-build inventory plus native cache-directory check, not a
general symbolic executor or proof of physical MMU state. The operand map is
from the C atomic lvalues and hand-reviewed PC-relative address producers.
Unknown exclusive-bearing functions fail closed. No firmware bytes exported.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
from collections import Counter
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from build_z7_module_host import ROOT

OBJECTS = {
 'z7_sound_enqueue':['z7_sound_playback'],
 'z7_sound_release':['z7_sound_playback'],
 'z7_shot_input':['z7_shot_job'],
 'z7_shot_discard':['z7_shot_job'],
 'z7_shot_trigger':['z7_shot_attempts','z7_shot_job'],
 'z7_shot_push':['z7_shot_ring_head'],
 'z7_shot_jpeg_defer':['z7_shot_jpeg_pending'],
 'z7_shot_worker':['z7_shot_job'],
 'z7_ip_still':['z7_vm_log+12'],
 'z7_ip_handler':['z7_ip_requests','z7_ip_rotated'],
 'z7_tf_still':['z7_tf_observed'],
 'z7_tf_edge':['z7_tf_released'],
 'z7_tf_input':['z7_tf_alarm_due','z7_tf_pending','z7_tf_still_pending','z7_tf_watchdog'],
 'z7_afo_service':['z7_afo_recenter'],
 'persistence_worker':['z7_sf_preview','z7_pn_full_pending','z7_pm_lock','z7_pmg_request'],
 'z7_sl_controller':['z7_sl_seen','z7_sl_queued','z7_sl_busy'],
 'z7_pn_input_dispatch':['z7_pn_full_owned'],
 'z7_td_set':['z7_td_generation'],
 'z7_vr_touched':['z7_pm_cancel'],
 'z7_vr_count_click':['z7_vr_clicks'],
 'z7_vr_callback':['z7_vr_events'],
 'z7_sl_menu_next':['z7_sl_previews'],
 'z7_ds_menu_next':['z7_ds_style'],
 'z7_wad_apply':[],
}


def sweep(directory):
 m=json.loads((directory/'module.json').read_text());packet=(directory/'Z7APP.BIN').read_bytes()
 assert hashlib.sha256(packet).hexdigest()==m['module_sha256']
 decoder=Cs(CS_ARCH_ARM,CS_MODE_THUMB);found={}
 mappings=m['mapping_symbols']
 for index,entry in enumerate(mappings):
  if entry['kind']!='t':continue
  stop=mappings[index+1]['address'] if index+1<len(mappings) else m['image_bytes']
  for i in decoder.disasm(packet[64+entry['address']:64+stop],entry['address']):
   if not (i.mnemonic.startswith(('ldrex','strex','swp')) or i.mnemonic=='clrex'):continue
   name=next(n for n,f in m['function_details'].items() if (f['address']&~1)<=i.address<(f['address']&~1)+f['bytes'])
   found.setdefault(name,[]).append(dict(offset=i.address,mnemonic=i.mnemonic,operand=i.op_str))
 return m,found


def main():
 p=argparse.ArgumentParser(description=__doc__)
 for key in ('module','previous','qemu','output'):p.add_argument('--'+key,type=Path,required=True)
 a=p.parse_args();assert not a.output.exists() and a.output.resolve().is_relative_to(ROOT/'.private')
 metadata,hits=sweep(a.module);old,previous=sweep(a.previous)
 q=json.loads(a.qemu.read_text());assert q['module_sha256']==metadata['module_sha256']
 assert q['passed']
 assert set(hits)==set(OBJECTS)
 assert set(previous)-set(hits)=={'sm_action','ndm_horizon','ndm_histogram'}
 assert set(hits)-set(previous)=={'z7_ds_menu_next'}
 # Common functions retain their exclusive instruction counts; register
 # allocation and GUI style-toggle inlining differ. No data-pool decodes.
 for name in set(hits)&set(previous):
  assert Counter(i['mnemonic'] for i in hits[name])==Counter(i['mnemonic'] for i in previous[name]),name
 ranges=q['native_cache_ranges'];base=q['module_base'];allocation=q['module_allocation_bytes']
 def cached(address,length=4):
  return any(r['cached'] and r['start']<=address and address+length<=r['end'] for r in ranges)
 assert cached(base,allocation)
 slots=(ROOT/'z7-native-modules/plugins/wide_af_detect_spans.h').read_text().split('wad_slots[WAD_SLOTS][3] = {',1)[1].split('};',1)[0]
 native_slots=[int(x,16) for x in re.findall(r'\{(0x[0-9a-f]+)u,',slots)]+[0xa18b6108,0xa181b998]
 rows=[]
 for name,items in hits.items():
  operands=[]
  for symbol in OBJECTS[name]:
   parts=symbol.split('+');offset=metadata['symbols'][parts[0]]+(int(parts[1]) if len(parts)>1 else 0)
   assert 0<=offset<allocation
   address=base+offset;assert cached(address) and not 0xa9700000<=address<0xa9800000
   operands.append(dict(object=symbol,storage='module global in cached heap allocation',offset=hex(offset),observed_address=hex(address)))
  if name=='z7_wad_apply':
   for address in native_slots:
    assert cached(address) and not 0xa9700000<=address<0xa9800000
    operands.append(dict(object='native callback slot',storage='native cached global',address=hex(address)))
  rows.append(dict(function=name,instructions=items,operands=operands,
                   clrex_has_memory_operand=False,stack_operands=False))
 counts=Counter(i['mnemonic'] for items in hits.values() for i in items)
 result=dict(passed=True,module_sha256=metadata['module_sha256'],previous_module_sha256=old['module_sha256'],
             counts=dict(counts),previous_counts=dict(Counter(i['mnemonic'] for items in previous.values() for i in items)),functions=len(rows),rows=rows,observed_module_base=hex(base),
             native_cached_range='0xa1800000..0xa9200000',no_a97_operands=True,
             operand_map_basis='C lvalues and hand-reviewed compiled address producers; not general dataflow proof',
             scope=__doc__,physical_mmu_verified=False,card_access=False)
 a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n')
 print('PASS legacy inventory: '+str(dict(counts))+' in '+str(len(rows))+' functions; legacy source objects compared against '+old['module_sha256'][:8])
 for row in rows:print(row['function']+': '+', '.join(x['object'] for x in row['operands']))
 print('All reviewed operands: cached module/native globals; no stack or A97 operands. Physical MMU not verified.')


if __name__=='__main__':main()
