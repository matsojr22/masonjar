"use strict";

const assert = require("assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const store = require("../js/store_v10");

const root = fs.mkdtempSync(path.join(os.tmpdir(), "v10-js-"));
const storePath = path.join(root, "run.v10zarr");
fs.mkdirSync(path.join(storePath, "max", "s001"), { recursive: true });
const manifest = {
	layout: "masonjar_v10",
	sections: {
		s001: {
			roles: {
				max: {
					shape: [4, 6],
					preview_shape: [1, 1],
					orientation: { applied_ops: ["flipX"], recorded: true },
				},
			},
		},
	},
	signature: "ignored-by-js-addressing",
};
fs.writeFileSync(path.join(storePath, "manifest.json"), JSON.stringify(manifest));
fs.writeFileSync(
	path.join(storePath, "zarr.json"),
	JSON.stringify({ layout: "masonjar_v10", zarr_consolidated_format: 1 }),
);

assert.strictEqual(store.isStoreDir(storePath), true);
const address = store.resolveSectionAddress(storePath, "s001", "max", "preview");
assert.strictEqual(address.layout, "masonjar_v10");
assert.strictEqual(address.sectionId, "s001");
assert.strictEqual(address.level, "preview");
assert.deepStrictEqual(address.shape, [1, 1]);
assert.deepStrictEqual(address.orientation.applied_ops, ["flipX"]);
const rows = store.indexRows(storePath, root, { role: "max", leafRel: "somata/max/run.v10zarr" });
assert.strictEqual(rows.length, 1);
assert.strictEqual(rows[0].sliceId, "s001");
assert.throws(() => store.resolveSectionAddress(storePath, "missing", "max"), /section missing/);

console.log("test-store-v10.js ok");
