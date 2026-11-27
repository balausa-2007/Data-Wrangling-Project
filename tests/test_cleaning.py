import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from cleaning import clean_data, ROOT

def test_real_data():
    raw = pd.read_csv(ROOT/'data/clean/parsed_raw_long.csv',low_memory=False)
    clean, log = clean_data(raw,ROOT/'data/raw')
    assert len(clean) == len(raw)
    assert clean.value.isna().sum() == raw.value.isna().sum()
    mask = clean.unit_original.eq('thousand persons')
    assert clean.loc[mask,'value'].equals(clean.loc[mask,'value_original']*1000)
    assert clean.loc[mask,'unit'].eq('persons').all()
    assert clean.speciality.isna().all()
    assert not clean.duplicated(['source_file','source_sheet','source_cell']).any()
    assert clean.loc[clean.unit.isna(),'review_required'].all()
