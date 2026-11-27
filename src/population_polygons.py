"""STEP 7: integrate explicitly reviewed population and boundary references."""
from pathlib import Path
import json
import pandas as pd
ROOT = Path(__file__).resolve().parents[1]

def integrate(employment, population):
    keys = ['geo_key', 'year']
    population = population.copy()
    population['year'] = pd.to_numeric(population.year, errors='raise').astype(int)
    population['population'] = pd.to_numeric(population.population, errors='raise')
    if population[keys].isna().any().any() or population.duplicated(keys).any():
        raise ValueError('Population keys must be non-null and unique')
    if (population.population.dropna() <= 0).any():
        raise ValueError('Population must be positive')
    if population[['source_url','reference_date']].isna().any().any():
        raise ValueError('Population source and reference date are required')
    dates = pd.to_datetime(population.reference_date, errors='raise')
    if not dates.dt.year.eq(population.year).all():
        raise ValueError('Reference date must belong to the declared year')
    result = employment.merge(population, on=keys, how='left', validate='many_to_one', indicator='population_match')
    assert len(result) == len(employment)
    assert result.value.equals(employment.value.reset_index(drop=True))
    result['population_review'] = result.population.isna() | result.boundary_review.fillna(True)
    return result

def main():
    clean = ROOT/'data/clean'
    ref = ROOT/'data/reference'
    data = pd.read_csv(clean/'employment_geo.csv', low_memory=False)
    keys = data.loc[data.geo_level.eq('district') & data.geo_key.notna(), ['geo_key','region','district','year']].drop_duplicates()
    keys.sort_values(['geo_key','year']).to_csv(clean/'district_population_keys.csv', index=False)
    ref.mkdir(parents=True, exist_ok=True)
    pop = ref/'population.csv'
    if not pop.exists():
        print('Population input missing: data/reference/population.csv. District keys exported; no values invented.')
        return
    result = integrate(data, pd.read_csv(pop))
    result.to_csv(clean/'employment_population.csv', index=False)
    print(result.population_match.value_counts())
    boundary = ref/'districts.geojson'
    mapping = ref/'boundary_mapping.csv'
    if not boundary.exists() or not mapping.exists():
        print('Boundary input or reviewed mapping missing; polygon integration pending.')
        return
    geo = json.loads(boundary.read_text(encoding='utf-8'))
    links = pd.read_csv(mapping, dtype={'shapeID':str,'kato':str})
    if links.shapeID.isna().any() or links.geo_key.isna().any() or links.duplicated('shapeID').any():
        raise ValueError('Each shape must have one reviewed geographic key')
    known = set(keys.geo_key)
    if not set(links.geo_key).issubset(known):
        raise ValueError('Unknown geographic keys in polygon mapping')
    lookup = links.set_index('shapeID').to_dict('index')
    seen = set()
    for feature in geo['features']:
        props = feature['properties']
        sid = str(props['shapeID'])
        if sid in seen: raise ValueError('Duplicate shapeID')
        seen.add(sid)
        match = lookup.get(sid)
        props['geo_key'] = match['geo_key'] if match else None
        props['boundary_year'] = int(match['boundary_year']) if match else None
        props['kato'] = str(match['kato']) if match and pd.notna(match['kato']) else None
    if not set(lookup).issubset(seen): raise ValueError('Mapping references nonexistent shapes')
    (clean/'districts_matched.geojson').write_text(json.dumps(geo,ensure_ascii=False),encoding='utf-8')
    print('Mapped polygons:', len(lookup), '/', len(seen))

if __name__ == '__main__':
    main()
