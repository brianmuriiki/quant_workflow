# Regional Intelligence Report

Generated: 2027-01-01T10:52:34.468166+00:00


Evidence states distinguish verified API/metadata observations from metadata-only, unchecked, unsupported and temporarily unavailable regions. Absence of evidence is not proof of unsupported status.

- Requested regions: 12 (CHN, ASI, USA, GLB, GBR, EUR, TWN, AMR, HKG, DEU, IND, ALL)
- Normalization: uppercase canonical region codes; `Twn` -> `TWN`
- Verified regions: ALL, AMR, ASI, CHN, DEU, EUR, GBR, GLB, HKG, IND, KOR, USA
- Status summary: metadata_only=0, requested_count=12, temporarily_unavailable=0, unchecked=0, unsupported=1, verified=12

## Regions

| Region | Status | Evidence level | Universes | Sources |
| --- | --- | --- | --- | --- |
| CHN | verified | authenticated_simulation_options | TOP2000U D0,1 (ds=75, fields=1052) | authenticated_options_schema, category_metadata, compatibility, dataset, field |
| ASI | verified | authenticated_simulation_options | MINVOL10M D1 (ds=158, fields=0); MINVOL1M D1 (ds=158, fields=751); TOP500 D1 (ds=158, fields=0) | authenticated_options_schema, category_metadata, compatibility, dataset, field |
| USA | verified | authenticated_simulation_options | TOP1000 D0,1 (ds=0, fields=0); TOP200 D0,1 (ds=0, fields=0); TOP2000 D0,1 (ds=0, fields=0); TOP3000 D0,1 (ds=0, fields=0); TOP500 D0,1 (ds=0, fields=0); TOPSP500 D0,1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| GLB | verified | authenticated_simulation_options | MINVOL10M D1 (ds=0, fields=0); MINVOL1M D1 (ds=0, fields=0); TOP3000 D1 (ds=0, fields=0); TOPDIV3000 D1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| GBR | verified | authenticated_simulation_options | TOP700 D0,1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| EUR | verified | authenticated_simulation_options | TOP1200 D0,1 (ds=0, fields=0); TOP2500 D0,1 (ds=0, fields=0); TOP400 D0,1 (ds=0, fields=0); TOP800 D0,1 (ds=0, fields=0); TOPCS1600 D0,1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| TWN | unsupported | authenticated_simulation_options | - | - |
| AMR | verified | authenticated_simulation_options | TOP600 D0,1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| HKG | verified | authenticated_simulation_options | TOP500 D1 (ds=0, fields=0); TOP800 D1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| DEU | verified | authenticated_simulation_options | TOP500 D0,1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| IND | verified | authenticated_simulation_options | TOP500 D1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |
| ALL | verified | authenticated_simulation_options | LARGE D1 (ds=0, fields=0); MEDIUM D1 (ds=0, fields=0); SMALL D1 (ds=0, fields=0) | authenticated_options_schema, category_metadata |

## Limitations

- Absence from cached metadata does not prove unsupported status.
- Universe counts are observations, not a complete platform list, unless evidence_level is authenticated_simulation_options.
- Dataset compatibility is never inherited by fields; field compatibility is reported separately in the field catalogue.

## Region notes

- ALL: ALL appears in category metadata as an aggregate marker; treat simulation-region support as unverified until an authenticated OPTIONS /simulations response confirms it.
