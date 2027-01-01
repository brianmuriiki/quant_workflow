# Regional Intelligence Report

Generated: 2027-01-01T03:48:08.422508+00:00


Evidence states distinguish verified API/metadata observations from metadata-only, unchecked, unsupported and temporarily unavailable regions. Absence of evidence is not proof of unsupported status.

- Requested regions: 12 (CHN, ASI, USA, GLB, GBR, EUR, TWN, AMR, HKG, DEU, IND, ALL)
- Normalization: uppercase canonical region codes; `Twn` -> `TWN`
- Verified regions: ASI, CHN
- Status summary: metadata_only=10, requested_count=12, temporarily_unavailable=0, unchecked=1, unsupported=0, verified=2

## Regions

| Region | Status | Evidence level | Universes | Sources |
| --- | --- | --- | --- | --- |
| CHN | verified | recorded_api_observations | TOP2000U D1 (ds=75, fields=1052) | category_metadata, compatibility, dataset, field |
| ASI | verified | recorded_api_observations | MINVOL10M D1 (ds=158, fields=0); MINVOL1M D1 (ds=158, fields=6); TOP500 D1 (ds=158, fields=0) | category_metadata, compatibility, field |
| USA | metadata_only | category_metadata_only | - | category_metadata |
| GLB | metadata_only | category_metadata_only | - | category_metadata |
| GBR | metadata_only | category_metadata_only | - | category_metadata |
| EUR | metadata_only | category_metadata_only | - | category_metadata |
| TWN | unchecked | no_evidence_collected | - | - |
| AMR | metadata_only | category_metadata_only | - | category_metadata |
| HKG | metadata_only | category_metadata_only | - | category_metadata |
| DEU | metadata_only | category_metadata_only | - | category_metadata |
| IND | metadata_only | category_metadata_only | - | category_metadata |
| ALL | metadata_only | category_metadata_only | - | category_metadata |

## Limitations

- Absence from cached metadata does not prove unsupported status.
- Universe counts are observations, not a complete platform list, unless evidence_level is authenticated_simulation_options.
- Dataset compatibility is never inherited by fields; field compatibility is reported separately in the field catalogue.

## Region notes

- USA: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- GLB: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- GBR: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- EUR: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- TWN: No local or authenticated evidence is available; absence from caches is not proof of unsupported status.
- TWN: TWN is a requested identifier and has not been observed in the local metadata cache yet.
- AMR: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- HKG: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- DEU: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- IND: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- ALL: Region appears in cached category metadata only; no universe/delay API evidence has been collected.
- ALL: ALL appears in category metadata as an aggregate marker; treat simulation-region support as unverified until an authenticated OPTIONS /simulations response confirms it.
