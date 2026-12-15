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
    assert len(files)==34, len(files)
    frames=[]
    for file in files:
        with Image.open(file) as im:
            assert im.size==(576,320), im.size
            crop=im.convert('RGB').crop((356,32,532,200))
            assert len(crop.getcolors(100000))>32, file
            frames.append(crop.resize((528,504),Image.Resampling.NEAREST))
    def wings(frame):
        pixels = frame.crop((220,215,284,299)).convert('RGB')
        return sum(n for n, (r,g,b) in pixels.getcolors(10000) if b-r>55 and g>115)
    counts = [wings(frames[i]) for i in (0,7,22,30)]
    print('Central blue wing pixels:', counts)
    assert max(counts[:2]) < min(counts[2:]), counts
    frames[7].save(out/'flight.png')
    frames[22].save(out/'hover.png')
    frames[0].save(out/'launch.gif', save_all=True, append_images=frames[1:], duration=100, loop=0, disposal=2)
    print(out)
