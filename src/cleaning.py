"""STEP 5: standardize parsed observations without changing raw workbooks."""
from pathlib import Path
import hashlib
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REGIONS = ['Акмолинская','Актюбинская','Алматинская','Атырауская','Западно-Казахстанская','Жамбылская','Карагандинская','Костанайская','Кызылординская','Мангистауская','Южно-Казахстанская','Павлодарская','Северо-Казахстанская','Туркестанская','Восточно-Казахстанская']
ALIASES = {r: r for r in REGIONS}
ALIASES.update({r+' область':r for r in REGIONS})
ALIASES.update({'Республика Казахстан':'Республика Казахстан','З-Казахстанская':'Западно-Казахстанская','В-Казахстанская':'Восточно-Казахстанская','С-Казахстанская':'Северо-Казахстанская','Ю-Казахстанская':'Южно-Казахстанская','Севеор-Казахстанская':'Северо-Казахстанская','Северо- Казахстанская':'Северо-Казахстанская'})
for r in ['Абай','Жетісу','Ұлытау']:
    ALIASES.update({r:r,'Область '+r:r})
for city in ['Астана','Алматы','Шымкент']:
    ALIASES.update({'г.'+city:'г. '+city,'г. '+city:'г. '+city})
ALIASES.update({"г. Нур Султан":"г. Астана", "г.Нур-Султан":"г. Астана"})
DISTRICT_FILES = ['Уровень безработицы','уровень занятости','промышленность','сельское,','сфера услуг']
KEY = ['source_file','source_sheet','source_cell']

def clean_data(df, raw_dir):
    """Return cleaned data and a log of decisions and affected rows."""
    df = df.copy()
    log = []
    def record(action, count, detail):
        log.append({'action':action,'affected_rows':int(count),'detail':detail})
    # Identical bytes are safe to deduplicate; similar tables are not.
    seen = {}
    for path in sorted(Path(raw_dir).rglob('*.xlsx')):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in seen:
            mask = df.source_file.eq(path.name)
            record('duplicate_file',mask.sum(),f'{path.name} = {seen[digest]}')
            df = df.loc[~mask].copy()
        else:
            seen[digest] = path.name
    exact = df.duplicated()
    record('exact_duplicate_rows',exact.sum(),'Only identical rows removed')
    df = df.drop_duplicates().copy()
    record('source_cell_conflicts',df.duplicated(KEY,keep=False).sum(),'Retained for review')
    df['year'] = pd.to_numeric(df.year,errors='coerce').astype('Int64')
    df['value_original'] = pd.to_numeric(df.value,errors='coerce')
    df['unit_original'] = df.unit
    thousands = df.unit.eq('thousand persons')
    df.loc[thousands,'value'] = df.loc[thousands,'value_original'] * 1000
    df.loc[thousands,'unit'] = 'persons'
    record('unit_conversion',(thousands & df.value.notna()).sum(),'Thousands multiplied by 1000; original retained')
    record('unknown_unit',df.unit.isna().sum(),'No guessed units; review before aggregation')
    record('missing_values',df.value.isna().sum(),'NaN and original flags preserved')
    record('formula_cells',df.is_formula.sum(),'Retained with original flag')
    df['period_type'] = df.period.map(lambda p: 'year' if p=='year' else 'quarter' if str(p).startswith('Q') else 'month' if str(p).startswith('M') else pd.NA)
    for col in ['row_label','parent_label','col_header_path']:
        df[col] = df[col].astype('string').str.strip().str.replace(r'\s+',' ',regex=True)
    df['region_original'] = df.row_label.where(df.row_label.isin(ALIASES))
    district = df.source_file.str.startswith(tuple(DISTRICT_FILES)) & df.row_level.gt(0)
    df.loc[district,'region_original'] = df.loc[district,'parent_label']
    df['district_original'] = df.row_label_raw.where(district)
    df['district'] = df.row_label.where(district).str.replace(r'^A','А',regex=True)
    df['economic_sector'] = pd.Series(pd.NA,index=df.index,dtype='string')
    sector_rows = df.source_sheet.isin(['Показатель ВЭД по регионам','Показатель ВЭД по РК','Показатель по ВЭД РК','Показатель КЗ РК','ВЭД','ВЭД и регион (2010-2024)','ВЭД и регион (2025-2026)','Самозан по ВЭД'])
    df.loc[sector_rows,'economic_sector'] = df.loc[sector_rows,'row_label']
    parts = df.col_header_path.str.split(' | ',regex=False)
    last = parts.str[-1]
    regional_sector = sector_rows & df.source_sheet.str.contains('регион',case=False)
    df.loc[regional_sector,'region_original'] = last[regional_sector].where(last[regional_sector].isin(ALIASES))
    national = sector_rows & ~regional_sector | df.source_sheet.str.startswith('Самозан по возр') | df.source_sheet.isin(['Самозан по ур обр','Самозан по факт отр часов','Самозанят по статусу занят','По стат участия в раб силе','по статусу','статус МОТ','2019-2026','2019-2026 по кварталам','Показатель по стат занят и генд','2010-2026'])
    df.loc[national,'region_original'] = 'Республика Казахстан'
    df['region'] = df.region_original.map(ALIASES)
    gender_sector = df.source_sheet.eq('Самозан по ВЭД по генд')
    df.loc[gender_sector,'economic_sector'] = parts.str[-2][gender_sector]
    df['geo_level'] = pd.Series(pd.NA,index=df.index,dtype='string')
    df.loc[df.region.notna(),'geo_level'] = 'region'
    df.loc[df.region.eq('Республика Казахстан'),'geo_level'] = 'country'
    df.loc[district,'geo_level'] = 'district'
    df['geo_key'] = df.region.where(~district,df.region+' | '+df.district)
    for prefix,sector in [('промышленность','Промышленность и строительство'),('сельское,','Сельское, лесное и рыбное хозяйство'),('сфера услуг','Сфера услуг')]:
        df.loc[df.source_file.str.startswith(prefix),'economic_sector'] = sector
    # Explicit dimensions only; never interpret education as speciality.
    df['age_group'] = df.block_title_raw.str.extract(r'(\d{2}\s*[-–]\s*\d{2})\s*(?:лет|год)',expand=False)
    age = df.source_sheet.eq('Возр. группы')
    df.loc[age,'age_group'] = last[age].str.extract(r'(\d{2}-\d{2})',expand=False)
    age = df.source_sheet.eq('Самозан по возр')
    df.loc[age,'age_group'] = df.loc[age,'col_header_path'].str.extract(r'в том числе в возрасте, лет \| ([^|]+)',expand=False).str.strip()
    df['education_level'] = last.where(df.source_sheet.eq('Ур. образования'))
    df.loc[df.source_sheet.eq('По стат участия в раб силе'),'education_level'] = df.row_label
    df['employment_status'] = df.row_label.where(df.source_sheet.isin(['по статусу','статус МОТ','Самозанят по статусу занят','Показатель по стат занят и генд','2019-2026 по кварталам']))
    edu = df.source_sheet.eq('Самозан по ур обр')
    df.loc[edu,'education_level'] = parts.str[-2][edu]
    status = df.source_sheet.eq('Показатель по статусу')
    df.loc[status,'employment_status'] = parts.str[-2][status]
    df['speciality'] = pd.NA
    df['occupation'] = df.block_title_raw.str.extract(r'профессию "([^"]+)"',expand=False)
    df['indicator'] = df.block_title_raw.fillna(df.indicator_name_meta)
    df['review_required'] = df.unit.isna() | df.region.isna() | (df.unit.eq('percent') & ~df.value.between(0,100) & df.value.notna())
    df['region_original'] = df.region_original.where(~(df.row_label.isin(ALIASES) & ~district),df.row_label_raw)
    monthly = df.source_sheet.eq('2010-2026')
    df.loc[monthly,'indicator'] = df.loc[monthly,'row_label']
    df['footnote'] = df.row_footnote_text
    df['source_row'] = df.excel_row
    record('unmapped_geography',df.region.isna().sum(),'Not inferred; review source dimensions')
    record('negative_values',df.value.lt(0).sum(),'Flag only, no removal')
    record('percent_out_of_range',(df.unit.eq('percent') & ~df.value.between(0,100) & df.value.notna()).sum(),'Flag only, no removal')
    return df, pd.DataFrame(log)

if __name__ == '__main__':
    folder = ROOT / 'data/clean'
    raw = pd.read_csv(folder/'parsed_raw_long.csv',low_memory=False,dtype={'indicator_code':'string','value_raw':'string'})
    clean, log = clean_data(raw,ROOT/'data/raw')
    clean.to_csv(folder/'employment_long.csv',index=False,encoding='utf-8-sig')
    log.to_csv(folder/'cleaning_log.csv',index=False,encoding='utf-8-sig')
    print(clean.shape)
    print(log.to_string(index=False))
