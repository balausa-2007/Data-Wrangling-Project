"""Parse official district population; retain source geography and missing flags."""
from pathlib import Path
import re
import pandas as pd
from openpyxl import load_workbook
ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'https://stat.gov.kz/ru/industries/socialstatistics/demography/dynamic-tables/'

def parse(path):
    sheet = load_workbook(path, data_only=True)['по районам']
    years = [sheet.cell(5,c).value for c in range(3,21)]
    assert years == list(range(2009,2027))
    regions = {}
    rows = []
    for row in sheet.iter_rows(min_row=7, max_col=20, values_only=True):
        code, name = str(row[0]), row[1]
        if not re.fullmatch(r'\d{9}',code) or not name: continue
        name = re.sub(r'^г\.\s*','г. ',str(name).strip())
        if code.endswith('0000000'):
            regions[code[:2]] = name
            continue
        region = regions[code[:2]]
        rows.append(dict(kato=code,region=region,district=name,**dict(zip(map(str,years),row[2:]))))
    long = pd.DataFrame(rows).melt(id_vars=['kato','region','district'],var_name='year',value_name='population_raw')
    long['year'] = long.year.astype(int)
    long['population'] = pd.to_numeric(long.population_raw,errors='coerce')
    long['geo_key'] = long.region + ' | ' + long.district
    long['reference_date'] = long.year.astype(str)+'-01-01'
    long['source_url'] = SOURCE
    # The workbook includes retrospective series under newer administrative names.
    cutoff = long.region.map({'Абай':2022,'Жетісу':2022,'Ұлытау':2022,'Алматинская':2022,'Карагандинская':2022,'Восточно-Казахстанская':2022,'Туркестанская':2018,'г. Шымкент':2018})
    long['boundary_review'] = cutoff.notna() & long.year.le(cutoff)
    long['eligible'] = ~long.boundary_review & long.population.gt(0)
    return long

def main():
    raw = ROOT/'data/raw/population'
    files = list(raw.glob('*.xlsx'))
    if len(files)!=1: raise ValueError('Place exactly one population XLSX in data/raw/population')
    data = parse(files[0])
    ref = ROOT/'data/reference'; ref.mkdir(parents=True,exist_ok=True)
    data.to_csv(ref/'population_audit.csv',index=False,encoding='utf-8-sig')
    cols = ['geo_key','year','population','source_url','reference_date','kato']
    valid = data.loc[data.eligible,cols].copy()
    if valid.duplicated(['geo_key','year']).any(): raise ValueError('Duplicate population keys')
    valid.to_csv(ref/'population.csv',index=False,encoding='utf-8-sig')
    print('District-year rows:',len(data),'Missing:',data.population.isna().sum(),'Boundary review:',data.boundary_review.sum(),'Eligible:',len(valid))
if __name__=='__main__': main()
