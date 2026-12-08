"""Independent geometric checks for generated sparse guide assets."""
import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
from composition_paths import paths,header
from spiral_geometry import fibonacci_arcs

class CompositionPathTests(unittest.TestCase):
    def test_header_is_reproducible_and_spiral_is_bounded_cubic_path(self):
        p=Path(__file__).resolve().parents[1]/'z7-native-modules/research/composition_path_assets.h'
        self.assertEqual(p.read_text(),header())
        _,w,h,commands,points=paths()[0]
        self.assertEqual(commands,[2]+[12]*11);self.assertEqual(len(points),68)
        self.assertTrue(all(-1e-8<=points[i]<=w+1e-8 and -1e-8<=points[i+1]<=h+1e-8 for i in range(0,len(points),2)))

    def test_spiral_cubic_radius_and_arc_endpoints(self):
        points=paths()[0][4];cursor=tuple(points[:2]);offset=2
        for cx,cy,r,a,b in fibonacci_arcs():
            control1=points[offset:offset+2];control2=points[offset+2:offset+4];end=points[offset+4:offset+6];offset+=6
            self.assertLess(math.dist(cursor,(cx+r*math.cos(a),cy+r*math.sin(a))),1e-8)
            self.assertLess(math.dist(end,(cx+r*math.cos(b),cy+r*math.sin(b))),1e-8)
            for j in range(21):
                t=j/20;s=1-t
                p=[s**3*cursor[i]+3*s*s*t*control1[i]+3*s*t*t*control2[i]+t**3*end[i] for i in (0,1)]
                self.assertLess(abs(math.dist(p,(cx,cy))-r),.03)
            cursor=tuple(end)

    def test_triangle_secondary_lines_are_perpendicular_to_main_diagonal(self):
        _,w,h,commands,p=paths()[1]
        self.assertEqual(commands,[2,4]*3)
        for start in (4,8):
            dx=p[start+2]-p[start];dy=p[start+3]-p[start+1]
            self.assertAlmostEqual(dx*w-dy*h,0,places=8)

if __name__=='__main__':unittest.main()
