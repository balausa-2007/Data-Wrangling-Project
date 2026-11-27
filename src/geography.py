"""STEP 6: preserve historical geography and prepare a name crosswalk."""
from pathlib import Path
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]
# Explicit spelling corrections; no boundary changes are applied to observations.
DISTRICT_ALIASES = {('Карагандинская','Hуринский район'):'Нуринский район', ('Костанайская','Hаурзумский район'):'Наурзумский район'}
SPLITS = {'Абай':('Восточно-Казахстанская',2022),'Жетісу':('Алматинская',2022),'Ұлытау':('Карагандинская',2022),'Туркестанская':('Южно-Казахстанская',2018),'г. Шымкент':('Южно-Казахстанская',2018)}

def crosswalk(df):
    df = df.copy()
    df['region_step5'] = df.region
    df['district_step5'] = df.district
    mask = df.region.isna() & df.source_sheet.eq('ВЭД и регион (2010-2024)') & df.col_header_path.eq('г. Нур-Султан')
    df.loc[mask,'region'] = 'г. Астана'
    df.loc[mask,'geo_level'] = 'region'
    for (region, old), new in DISTRICT_ALIASES.items():
        df.loc[df.region.eq(region) & df.district.eq(old),'district'] = new
    district = df.geo_level.eq('district')
    df['geo_key'] = df.region.where(~district, df.region + ' | ' + df.district)
    df['geo_status'] = 'mapped_name'
    df.loc[df.geo_key.isna(),'geo_status'] = 'unresolved'
    blank = df.region.isna() & df.row_label.eq('-') & df.value.isna()
    df.loc[blank,'geo_status'] = 'unlabelled_missing_observation'
    df['boundary_review'] = False
    for new,(old,year) in SPLITS.items():
        df.loc[df.region.eq(new) & df.year.le(year) & df.value.notna(),'boundary_review'] = True
        df.loc[df.region.eq(old) & df.year.eq(year) & df.value.notna(),'boundary_review'] = True
    df.loc[df.region.eq('Южно-Казахстанская') & df.year.gt(2018) & df.value.notna(),'boundary_review'] = True
    df['review_required'] = df.geo_key.isna() | df.unit.isna() | (df.unit.eq('percent') & ~df.value.between(0,100) & df.value.notna()) | df.boundary_review
    lookup = df.loc[df.geo_key.notna(),['region_step5','district_step5','region','district','geo_level','geo_key']].drop_duplicates()
    coverage = df.loc[df.geo_key.notna() & df.value.notna()].groupby('geo_key').year.agg(first_observed_year='min',last_observed_year='max').reset_index()
    lookup = lookup.merge(coverage,on='geo_key',how='left',validate='many_to_one')
    changes = pd.DataFrame([{'old_region':old,'new_region':new,'change_year':year,'rule':'Keep source geography; do not redistribute historical values'} for new,(old,year) in SPLITS.items()])
    log = pd.DataFrame([('region_alias',int(mask.sum())),('district_spelling',int((df.district_step5.fillna('')!=df.district.fillna('')).sum())),('unlabelled_missing',int(blank.sum())),('unresolved_geography',int(df.geo_key.isna().sum())),('boundary_review',int(df.boundary_review.sum()))],columns=['action','affected_rows'])
    return df,lookup,changes,log

if __name__ == '__main__':
    folder = ROOT/'data/clean'
    data = pd.read_csv(folder/'employment_long.csv',low_memory=False)
    result,lookup,changes,log = crosswalk(data)
    assert len(result)==len(data)
    assert result.value.equals(data.value)
    for name,frame in [('employment_geo',result),('geographic_crosswalk',lookup),('boundary_changes',changes),('geography_log',log)]:
        frame.to_csv(folder/f'{name}.csv',index=False,encoding='utf-8-sig')
    print(result.shape)
    print(log.to_string(index=False))
