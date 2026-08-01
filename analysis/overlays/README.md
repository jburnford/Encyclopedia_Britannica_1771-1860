# Curated overlays

Hand-curated scholarly data that cannot be derived from the corpus or the
NLS metadata. Small CSVs, joined into queries by `eb` (+ `volume_num` or
`lineage_key`). Every row needs a `source` — these tables exist precisely
to keep parametric LLM "knowledge" out of the report's evidence chain.

## volume_dates.csv — fascicle publication dates

The METS `date_issued` is **edition-level**: all 18 volumes of the 3rd
edition say "1797" (the completed set's title page), though issuing ran
1788–1797. Whether MIRACLE's anti-Hume apparatus is pre- or
post-Revolution turns on the *volume* date, so this matters for any
1790s claim. Fill from the bibliographical literature (e.g. Kafker &
Loveland, *The Early Britannica*; ESTC records), one row per volume
where a real date is known.

Columns: `eb, volume_num, date_issued, source`

## authorship.csv — contributor attributions

Perspective change is often contributor change (the 3rd edition's
apologetics vs the 8th's German-informed THEOLOGY). Signed articles in
the 7th/8th editions and the attribution scholarship cover the major
treatises. One row per (article version, person) claim.

Columns: `eb, lineage_key, headword, contributor, basis, source`
  basis: signed | initialed | attributed | editorial
