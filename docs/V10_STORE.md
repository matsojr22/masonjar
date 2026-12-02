# Mason Jar v10 store

Layout id: `masonjar_v10`. A run is one directory whose `zarr.json` has `"layout": "masonjar_v10"`. New stores use a `.v10zarr` suffix. This file is the contract. It has no keys, no allowlist, and no machine paths.

## Chunks

One file is one section, or one Z plane of a section. A 2-D section is `{role}/{sectionId}/full.mj10`. A 3-D stack is `{role}/{sectionId}/z0000.mj10`, `z0001.mj10`, and so on. The 5% level uses the same split with names `preview.mj10` or `preview_z0000.mj10`. The 5% level keeps every 20th pixel on Y and X (`round(1 / 0.05)`).

Roles are the pipeline names: `max`, `dapi`, `somata`, `starters`, `labels`, `boxes`, `roi`, `count`, plus any other channel group written by a tool. Section ids are stems (`M457_s047`). Label maps use dtype `uint32`. Detection boxes are a JSON list inside an encrypted chunk, not a pickle.

## Chunk bytes

| Offset | Field |
| --- | --- |
| 0 | magic `MJ10` |
| 4 | version byte |
| 5 | flags |
| 6 | header length, uint16 big-endian |
| 8 | header JSON, canonical (sorted keys, no extra space) |
| then | nonce |
| then | ciphertext |
| last 32 | MAC |

The header carries `section_id`, `role`, `level` (`full` or `preview`), `z`, `shape`, `dtype`, and `orientation`. The payload is ciphertext. A bad MAC raises `StoreV10Error` code `bad_mac` with message `v10 chunk MAC rejected`. A truncated or non-`MJ10` blob raises code `bad_header`. The key schedule is not part of this public document.

## Manifest and orientation

`manifest.json` lists every section: shape, dtype, `chunks` (`section` or `z`), levels, and orientation. `settings.json` repeats the short run settings so a person can read them. `zarr.json` is consolidated Zarr group metadata pointing at the same layout. Chunk payloads are not plain Zarr blocks.

`orientation` is `{ "applied_ops": [...], "recorded": true }`, written in the same call as the pixels. `applied_ops` records what was done to those pixels. An empty list means this write recorded identity. It does not mean an older file was never mirrored.

The manifest is signed. `open_store` checks that signature and checks that every listed full-resolution chunk file exists. A missing chunk raises code `missing_section` with message `v10 store failed closed`.

## Grant

Reads and writes require a grant cached under the v10 home, never under the live `~/.masonjar` directory. The grant is an Ed25519 signature. The public key is `py/v10_public_key.hex`. The private key is not in this repository. How the data key is unwrapped is not in this document.

Missing grant: code `grant_required`. Expired past the offline grace: code `grant_expired`, and the write is refused. The packaged app does not serve grants on an open HTTP port. The broker accepts only the Mason Jar image the operating system reports.

## What stays a normal file

ImageJ dual-export TIFFs and the collate CSV that a person opens outside Mason Jar stay ordinary files. v1 bundles are unchanged.
