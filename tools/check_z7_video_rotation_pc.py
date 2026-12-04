"""Write ISO video track matrices into real synthetic movies and read them (MIT).

FFmpeg supplies five MJPEG media frames. This writer changes only the 36 tkhd
matrix bytes. A bounded independent atom parser reads the rotation; FFmpeg also
decodes every result. These are PC fixtures, not movies from the Z7 encoder.
"""
import argparse,hashlib,json,math,shutil,struct,subprocess
from pathlib import Path
from prepare_flash_review import require_private_output

def atoms(data,lo=0,hi=None):
    hi=len(data) if hi is None else hi;cursor=lo
    while cursor<hi:
        if cursor+8>hi:raise ValueError('Truncated atom')
        size,tag=struct.unpack_from('>I4s',data,cursor);header=8
        if size==1:
            if cursor+16>hi:raise ValueError('Truncated extended atom')
            size=struct.unpack_from('>Q',data,cursor+8)[0];header=16
        elif size==0:size=hi-cursor
        if not header<=size<=hi-cursor:raise ValueError('Invalid atom size')
        yield tag,cursor,cursor+header,cursor+size
        cursor+=size

def video_matrix_offset(data):
    tracks=[]
    for tag,_,start,end in atoms(data):
        if tag!=b'moov':continue
        for child,_,ts,te in atoms(data,start,end):
            if child!=b'trak':continue
            matrix=None;video=False
            for kind,_,bs,be in atoms(data,ts,te):
                if kind==b'tkhd':
                    version=data[bs]
                    if version not in (0,1):raise ValueError('Unknown tkhd version')
                    matrix=bs+(40 if version==0 else 52)
                    if matrix+44>be:raise ValueError('Short track header')
                if kind==b'mdia':
                    for sub,_,hs,he in atoms(data,bs,be):
                        if sub==b'hdlr' and hs+12<=he and data[hs+8:hs+12]==b'vide':video=True
            if video and matrix is not None:tracks.append(matrix)
    if len(tracks)!=1:raise ValueError('Expected exactly one video track')
    return tracks[0]

def read_rotation(data):
    offset=video_matrix_offset(data);m=struct.unpack_from('>9i',data,offset)
    if m[2]!=0 or m[5]!=0 or m[8]!=1<<30:raise ValueError('Unexpected projective matrix')
    if m[0]*m[0]+m[3]*m[3]!=(1<<32) or m[0]!=m[4] or m[1]!=-m[3]:raise ValueError('Not a unit quarter turn')
    return round(math.degrees(math.atan2(m[3],m[0])))%360

def write_rotation(data,degrees):
    # Compute our own signed fixed-point matrix, without the firmware helper.
    angle=math.radians(degrees);c=round(math.cos(angle))*65536;s=round(math.sin(angle))*65536
    matrix=struct.pack('>9i',c,-s,0,s,c,0,0,0,1<<30)
    p=video_matrix_offset(data);return data[:p]+matrix+data[p+36:]

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();out=require_private_output(a.output);out.mkdir(parents=True)
    ffmpeg=shutil.which('ffmpeg');assert ffmpeg,'FFmpeg is needed to create and decode real media fixtures'
    probe=shutil.which('ffprobe')
    if not probe and Path(ffmpeg).with_name('ffprobe.exe').is_file():probe=str(Path(ffmpeg).with_name('ffprobe.exe'))
    checks=[];files=[]
    def check(n,ok):assert ok,n;checks.append(n)
    for suffix in ('mov','mp4'):
        base=out/('base.'+suffix)
        command=[ffmpeg,'-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=64x32:rate=5:duration=1',
                 '-c:v','mjpeg','-q:v','3','-pix_fmt','yuvj420p','-an',str(base)]
        run=subprocess.run(command,capture_output=True);assert run.returncode==0,run.stderr.decode(errors='replace')
        source=base.read_bytes();offset=video_matrix_offset(source)
        check(suffix+'-real-JPEG-media',any(tag==b'mdat' and b'\xff\xd8' in source[start:end] for tag,_,start,end in atoms(source)))
        for pose,degrees in ((0,0),(1,90),(2,270),(3,180)):
            data=source if pose==0 else write_rotation(source,degrees)
            path=out/f'pose-{pose}.{suffix}';path.write_bytes(data)
            check(f'{suffix}-pose-{pose}-parser-rotation',read_rotation(data)==degrees)
            check(f'{suffix}-pose-{pose}-only-matrix-changed',data[:offset]==source[:offset] and data[offset+36:]==source[offset+36:])
            run=subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-i',str(path),'-f','null','-'],capture_output=True)
            check(f'{suffix}-pose-{pose}-player-decodes',run.returncode==0)
            if probe:
                run=subprocess.run([probe,'-v','error','-select_streams','v:0','-show_entries','stream_side_data=rotation','-of','json',str(path)],capture_output=True,check=True)
                report=json.loads(run.stdout);(out/f'pose-{pose}-{suffix}-ffprobe.json').write_bytes(run.stdout)
                rotations=[side['rotation'] for stream in report.get('streams',[]) for side in stream.get('side_data_list',[]) if 'rotation' in side]
                check(f'{suffix}-pose-{pose}-ffprobe-rotation',(round(rotations[0])%360 if rotations else 0)==degrees)
            files.append(dict(path=path.name,pose=pose,rotation=degrees,sha256=hashlib.sha256(data).hexdigest(),bytes=len(data),matrix_hex=data[offset:offset+36].hex()))
    result=dict(passed=True,count=len(checks),checks=checks,files=files,ffprobe=probe,parser_reads_rotation=True,
                ffmpeg_decodes=True,camera_media=False,writer_changes_only_tkhd_matrix=True,scope=__doc__)
    (out/'result.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(dict(passed=True,count=len(checks),ffprobe=probe)))

if __name__=='__main__':main()
