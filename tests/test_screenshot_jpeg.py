"""Exact MIT screenshot codec on the host: structure, orientation, scale, bounds."""
import io
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from PIL import Image, JpegImagePlugin
ROOT=Path(__file__).resolve().parents[1]
ZIG=ROOT/'.private/toolchain/zig-x86_64-windows-0.15.2/zig.exe'

@unittest.skipUnless(ZIG.is_file() and os.name=='nt','Windows lab Zig toolchain required')
class ScreenshotJPEGTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT/'.private/tests').mkdir(parents=True,exist_ok=True)
        cls.tmp=tempfile.TemporaryDirectory(dir=ROOT/'.private/tests')
        cls.directory=Path(cls.tmp.name);cls.exe=cls.directory/'codec.exe'
        subprocess.run([str(ZIG),'cc','-O2',str(ROOT/'tools/z7_screenshot_jpeg_host.c'),'-o',str(cls.exe)],check=True,capture_output=True)
        im=Image.new('RGBA',(720,480));p=im.load()
        for y in range(480):
            for x in range(720):p[x,y]=(x*255//719,y*255//479,30 if x<360 else 200,255)
        cls.source=im.convert('RGB');cls.rgba=cls.directory/'input.rgba';cls.rgba.write_bytes(im.tobytes())
        cls.jpeg=cls.directory/'output.jpg'
        run=subprocess.run([str(cls.exe),str(cls.rgba),str(cls.jpeg)],check=True,capture_output=True,text=True)
        cls.lengths=list(map(int,run.stdout.split()));cls.data=cls.jpeg.read_bytes()
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_main_is_2160x1440_422_top_down_three_times(self):
        im=Image.open(io.BytesIO(self.data));im.load()
        self.assertEqual(im.size,(2160,1440));self.assertEqual(JpegImagePlugin.get_sampling(im),1)
        for x,y in [(30,30),(300,220),(650,440)]:
            want=self.source.getpixel((x,y));got=im.getpixel((3*x+1,3*y+1))
            self.assertLessEqual(max(abs(a-b) for a,b in zip(want,got)),5)
    def test_exif_thumbnail_and_metadata(self):
        im=Image.open(io.BytesIO(self.data));exif=im.getexif();self.assertEqual(exif[0x112],1)
        self.assertEqual(exif[0x110],'NIKON Z 7');self.assertEqual(exif[0x132],'2026:12:11 21:30:15')
        t=self.data[12:];next_ifd=struct.unpack_from('<I',t,8+2+12*10)[0];self.assertEqual(next_ifd,480)
        tags={struct.unpack_from('<H',t,482+12*i)[0]:struct.unpack_from('<I',t,490+12*i)[0] for i in range(7)}
        self.assertEqual(tags[0x201],1024)
        thumb=Image.open(io.BytesIO(t[tags[0x201]:tags[0x201]+tags[0x202]]));thumb.load()
        self.assertEqual(thumb.size,(160,120));self.assertEqual(JpegImagePlugin.get_sampling(thumb),1)
    def test_mpf_preview_offsets_and_independent_decode(self):
        im=Image.open(io.BytesIO(self.data));mp=im._getmp();self.assertEqual(mp[0xb001],3)
        entries=mp[0xb002];self.assertEqual(entries[0]['Size'],self.lengths[0]+self.lengths[1]+128)
        origin=self.data.index(b'MPF\0')+4
        for entry,size in zip(entries[1:],[(640,424),(1620,1080)]):
            start=origin+entry['DataOffset'];raw=self.data[start:start+entry['Size']]
            self.assertTrue(raw.endswith(b'\xff\xd9'));pic=Image.open(io.BytesIO(raw));pic.load()
            self.assertEqual(pic.size,size);self.assertEqual(JpegImagePlugin.get_sampling(pic),1)
        self.assertEqual(len(self.data),sum(self.lengths[:4])+128)
    def test_workspace_fits_single_large_buffer_tail(self):
        self.assertLess(self.lengths[4]+720*480*4+192,1280*1024*4)
        self.assertLess(self.lengths[1],32768)
    def test_capture_cancellation_does_not_create_output(self):
        out=self.directory/'cancelled.jpg'
        run=subprocess.run([str(self.exe),str(self.rgba),str(out),'2'],capture_output=True)
        self.assertEqual(run.returncode,5);self.assertFalse(out.exists())

if __name__=='__main__':unittest.main()
