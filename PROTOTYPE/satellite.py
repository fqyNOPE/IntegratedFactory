"""PROTOTYPE / 一次性 · 卫星发射外观预览"""
from pathlib import Path
import os, shutil, subprocess, sys, tempfile

root = Path(__file__).resolve().parents[1]
os.chdir(root)
deps = Path(os.getenv('MINDUSTRY_INIT_DIR', Path.home()/'.dsh/skills/mindustry-init'))/'dependencies'
check = '--check' in sys.argv
out = root/'.scratch/satellite'
out.mkdir(parents=True, exist_ok=True)
subprocess.run([deps/'gradle/9.4.1/bin/gradle.bat', '-Dorg.gradle.jvmargs=-Dfile.encoding=UTF-8', 'jar', '--offline', '--console=plain'], check=True)
with tempfile.TemporaryDirectory(prefix='satellite-') as tmp:
    data = Path(tmp)
    (data/'mods').mkdir()
    shutil.copy('build/libs/IntegratedFactoryDesktop.jar', data/'mods')
    cmd = ['java', f'-Dmindustry.data.dir={data}', '-Dmod.probe.scenario=visual', '-Dprototype.satellite=true',
           f'-Dmod.probe.screenshot={str(check).lower()}', '-jar', deps/'v160.8/Mindustry.jar', '-maximized','false','-width','1280','-height','720']
    if not check:
        sys.exit(subprocess.call(cmd, cwd=data))
    from PIL import Image
    log = out/'client.log'
    with log.open('wb') as f:
        result = subprocess.run(cmd, cwd=data, stdout=f, stderr=subprocess.STDOUT, timeout=75)
    text = log.read_text(encoding='utf8', errors='replace')
    print('\n'.join(line for line in text.splitlines() if 'SAT frame=' in line or 'FAIL' in line))
    result.check_returncode()
    assert text.count('SAT frame=') == 8 and 'state=FAILED' not in text, log
    files = sorted((data/'screenshots').glob('*.png'))
    assert len(files)==74, len(files)
    frames=[]
    for file in files:
        with Image.open(file) as im:
            assert im.size==(576,320), im.size
            crop=im.convert('RGB').crop((356,32,532,200))
            assert len(crop.getcolors(100000))>32, file
            frames.append(crop.resize((528,504),Image.Resampling.NEAREST))
    red = frames.pop()
    def engines(frame, color=(255,211,127)):
        pixels = frame.crop((220,215,284,299)).convert('RGB')
        return sum(n for n, rgb in pixels.getcolors(10000) if max(abs(a-b) for a,b in zip(rgb,color)) <= 3)
    crux = (242,85,85)
    print('Crux engine pixels:', engines(red, crux))
    assert engines(red, crux) > 90 and engines(frames[22], crux) == 0, 'Crux color'
    assert engines(frames[22]) > engines(red) + 90, 'Sharded color'
    red.save(out/'crux.png')
    counts = [engines(frames[i]) for i in (0,7,22,30)]
    print('Engine pixels:', counts)
    assert len(set(map(engines, frames[21:30]))) >= 3, 'static engines'
    assert engines(frames[33]) > 90 and engines(frames[70]) == 0, 'hover or docking'
    assert max(counts[:2]) < min(counts[2:]), counts
    def pad_pixels(frame):
        area = frame.crop((4,345,156,500))
        return sum(n for n, (r,g,b) in area.getcolors(100000) if r>200 and g>165 and b>95)
    bursts = [pad_pixels(frames[i]) for i in (0,4,70)]
    print('Pad pixels (idle, ignition, impact):', bursts)
    assert min(bursts[1:]) > bursts[0] + 120, bursts
    frames[4].save(out/'ignition.png')
    frames[70].save(out/'impact.png')
    frames[11].save(out/'flight.png')
    halo = frames[11].crop((146,290,178,320))
    assert sum(n for n,(r,g,b) in halo.getcolors(1024) if r > 150 and g > 120) > 250, 'peak halo'
    frames[14].save(out/'boost.png')
    frames[0].save(out/'ascent.gif', save_all=True, append_images=frames[1:28], duration=100, loop=0, disposal=2)
    frames[22].save(out/'hover.png')
    frames[0].save(out/'launch.gif', save_all=True, append_images=frames[1:], duration=100, loop=0, disposal=2)
    print(out)
