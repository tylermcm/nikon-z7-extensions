"""MIT. Synthetic assembler-generated instructions, never firmware bytes."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from audit_z7_host_no_exclusives import forbidden
from keystone import Ks,KS_ARCH_ARM,KS_MODE_THUMB,KS_MODE_ARM


class ExclusiveAuditTests(unittest.TestCase):
    def test_every_exclusive_width_and_clrex_is_rejected(self):
        for text in ['ldrex r0,[r1]','strex r0,r1,[r2]','ldrexb r0,[r1]',
                     'ldrexh r0,[r1]','ldrexd r0,r1,[r2]','strexb r0,r1,[r2]',
                     'strexh r0,r1,[r2]','strexd r0,r1,r2,[r3]','clrex']:
            with self.subTest(text=text):
                raw=bytes(Ks(KS_ARCH_ARM,KS_MODE_THUMB).asm(text)[0])
                self.assertTrue(forbidden(raw))
    def test_arm_swap_is_rejected(self):
        for text in ['swp r0,r1,[r2]','swpb r0,r1,[r2]']:
            raw=bytes(Ks(KS_ARCH_ARM,KS_MODE_ARM).asm(text)[0])
            self.assertTrue(forbidden(raw,thumb=False))
    def test_ordinary_accesses_and_barriers_are_allowed(self):
        raw=bytes(Ks(KS_ARCH_ARM,KS_MODE_THUMB).asm('ldr r0,[r1]; dmb sy; str r0,[r1]; bx lr')[0])
        self.assertEqual(forbidden(raw),[])

    def test_retired_uncached_atomic_profiles_cannot_be_built(self):
        from build_z7_module_host import build_image
        for option in ['highlight_hooks','parameter_hooks','frame_permission_hooks','cached_frame_permission_hooks',
                       'owned_frame_coordination_hooks','native_warning_transaction_hooks','native_cache_copy_hooks',
                       'graphics_queue_hooks','navigation_hooks','touch_hooks']:
            with self.subTest(option=option),self.assertRaisesRegex(ValueError,'NO-GO'):
                build_image(b'',display_hooks=True,**{option:True})

    def test_nonwaiting_two_role_admission_all_sc_interleavings(self):
        # DMB edges require these ordinary accesses to remain in this order.
        # This checks the algorithm, not ARM hardware/cache/task affinity.
        def walk(pc,flags,turn,seen,critical):
            if pc==(6,6):return 1
            total=0
            for role in (0,1):
                if pc[role]==6:continue
                step=pc[role];p=list(pc);f=list(flags);s=[list(x) for x in seen];c=list(critical);t=turn
                if step==0:f[role]=1
                elif step==1:t=1-role
                elif step==2:s[role][0]=f[1-role]
                elif step==3:s[role][1]=t
                elif step==4:
                    if s[role][0] and s[role][1]==1-role:f[role]=0
                    else:c[role]=1
                else:c[role]=0;f[role]=0
                self.assertFalse(c[0] and c[1])
                p[role]+=1;total+=walk(tuple(p),tuple(f),t,tuple(tuple(x) for x in s),tuple(c))
            return total
        self.assertEqual(walk((0,0),(0,0),0,((0,0),(0,0)),(0,0)),924)
