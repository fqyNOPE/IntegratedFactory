"""PROTOTYPE / 一次性 · 卫星发射外观预览"""
from pathlib import Path
import os, re, shutil, subprocess, sys, tempfile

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
    sat = [dict(re.findall(r'(\w+)=([^\s]+)', line.split('SAT frame=', 1)[1]))
           for line in text.splitlines() if 'SAT frame=' in line]
    progress = [float(item['progress']) for item in sat]
    print('Flight progress samples:', progress)
    for i in (0, 4):
        assert progress[i] == 0 and 0 < progress[i + 1] < 1 and progress[i + 2] == progress[i + 3] == 1, progress
    assert all(progress[i + 1] >= progress[i] for i in (0, 4)), progress
    files = sorted((data/'screenshots').glob('*.png'))
    assert len(files)==75, len(files)
    raw = out/'raw'
    if raw.exists(): shutil.rmtree(raw)
    raw.mkdir(exist_ok=True)
    for file in files: shutil.copy2(file, raw/file.name)
    frames=[]
    for file in files:
        with Image.open(file) as im:
            assert im.size==(576,320), im.size
            crop=im.convert('RGB').crop((356,32,532,200))
            assert len(crop.getcolors(100000))>32, file
            frames.append(crop.resize((528,504),Image.Resampling.NEAREST))
    red_hover = frames.pop()
    red = frames.pop()
    red.save(out/'crux-flight.png')
    red_hover.save(out/'crux-hover.png')
    frames[4].save(out/'ignition.png')
    frames[70].save(out/'impact.png')
    frames[11].save(out/'flight.png')
    frames[14].save(out/'boost.png')
    frames[0].save(out/'ascent.gif', save_all=True, append_images=frames[1:28], duration=100, loop=0, disposal=2)
    frames[22].save(out/'hover.png')
    frames[0].save(out/'launch.gif', save_all=True, append_images=frames[1:], duration=100, loop=0, disposal=2)
    def count(frame, test):
        return sum(n for n, rgb in frame.getcolors(528*504) if test(*rgb))
    def is_yellow(r, g, b):
        return r >= 190 and g >= 140 and g - b >= 40 and r - g <= 70
    def is_red(r, g, b):
        return r >= 170 and r - g >= 45 and r - b >= 55
    def is_white(r, g, b):
        return r >= 250 and g >= 250 and b >= 250
    def is_warm(r, g, b):
        return r >= 235 and g >= 200 and b >= 100
    idle, hover, flight = frames[0], frames[22], frames[2:20]
    warm = [count(frame, is_warm) for frame in flight]
    whites = [count(frame, is_white) for frame in flight]
    yellow = max(count(frame, is_yellow) for frame in flight)
    red_light = count(red, is_red)
    print('Bright flight pixels (peak / idle / hover):', max(warm), count(idle, is_warm), count(hover, is_warm))
    print('White-hot pixels (yellow / red):', max(whites), count(red, is_white))
    print('Team hue pixels (yellow peak / red flight):', yellow, red_light)
    assert max(warm) > 10 * max(count(idle, is_warm), count(hover, is_warm))
    assert max(whites) > 10 * count(hover, is_white)
    assert yellow > 3 * max(count(frame, is_red) for frame in flight)
    assert red_light > 5 * count(red, is_yellow)
    assert red_light > count(red_hover, is_red) + 5000
    assert count(red, is_white) > 10 * count(red_hover, is_white)
    def pad_pixels(frame):
        area = frame.crop((4,345,156,500))
        return sum(n for n, (r,g,b) in area.getcolors(100000) if r>200 and g>165 and b>95)
    bursts = [pad_pixels(frames[i]) for i in (0,4,70)]
    print('Pad pixels (idle, ignition, impact):', bursts)
    assert min(bursts[1:]) > bursts[0] + 120, bursts
    print(out)
