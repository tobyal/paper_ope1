"""Regression for confusing busy disks with delayed I/O; no network requests."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
pytestmark=pytest.mark.skipif(sys.platform=='win32',reason='Server controller uses Linux leases')

def samples(wait_ms, iowait=.004, busy=.96):
    before={'read_count':0,'write_count':0,'read_time':0,'write_time':0,'busy_time':0}
    after={'read_count':10000,'write_count':0,'read_time':10000*wait_ms,'write_time':0,'busy_time':300000*busy}
    return [{'epoch':0,'disk_io':{'sdb':before},'cpu_times':{'user':0,'iowait':0,'guest':0}},
            {'epoch':300,'disk_io':{'sdb':after},'cpu_times':{'user':300*(1-iowait),'iowait':300*iowait,'guest':0}}]

def test_busy_but_fast_disk_does_not_throttle_network():
    from stage1c_adaptive_controller import disk_latency_pressure
    r=disk_latency_pressure(samples(1.18))
    assert r['busy_fraction']==.96 and not r['pressure']

@pytest.mark.parametrize('wait,iowait',[(50,.004),(1.18,.10)])
def test_actual_delay_keeps_pressure_backoff(wait,iowait):
    from stage1c_adaptive_controller import disk_latency_pressure
    assert disk_latency_pressure(samples(wait,iowait))['pressure']
