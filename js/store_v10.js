"use strict";

var fs = require("fs");
var path = require("path");

var LAYOUT = "masonjar_v10";

function isStoreDir(dirPath) {
	if (!dirPath) {
		return false;
	}
	var marker = path.join(dirPath, "zarr.json");
	if (!fs.existsSync(marker)) {
		return false;
	}
	try {
		var doc = JSON.parse(fs.readFileSync(marker, "utf8"));
		return doc && doc.layout === LAYOUT;
	} catch (_err) {
		return false;
	}
}

function readManifest(storePath) {
	var text = fs.readFileSync(path.join(storePath, "manifest.json"), "utf8");
	var manifest = JSON.parse(text);
	if (!manifest || manifest.layout !== LAYOUT) {
		throw new Error("v10 manifest layout rejected");
	}
	return manifest;
}

function resolveSectionAddress(storePath, sectionId, role, level) {
	if (!isStoreDir(storePath)) {
		throw new Error("not a v10 store");
	}
	var manifest = readManifest(storePath);
	var section = manifest.sections && manifest.sections[sectionId];
	if (!section || !section.roles || !section.roles[role]) {
		throw new Error("v10 manifest section missing");
	}
	return {
		layout: LAYOUT,
		storePath: storePath,
		sectionId: sectionId,
		role: role,
		level: level || "full",
		orientation: section.roles[role].orientation || null,
		shape: level === "preview" ? section.roles[role].preview_shape : section.roles[role].shape,
	};
}

function indexRows(storePath, bundleRoot, leaf) {
	var manifest = readManifest(storePath);
	var rows = [];
	var sections = manifest.sections || {};
	Object.keys(sections).forEach(function (sectionId) {
		var roles = sections[sectionId].roles || {};
		Object.keys(roles).forEach(function (role) {
			var relPath = path
				.relative(bundleRoot, path.join(storePath, role, sectionId))
				.split(path.sep)
				.join("/");
			rows.push({
				sliceId: sectionId,
				role: leaf.role,
				storeRole: role,
				leafRel: leaf.leafRel,
				relPath: relPath,
				basename: sectionId + ".v10zarr",
				size: 0,
				mtime: new Date().toISOString(),
				metadata: {},
				orientation: roles[role].orientation || {
					aspectRatio: null,
					landscape: null,
					exifOrientation: null,
				},
				outputs: {},
				layout: LAYOUT,
			});
		});
	});
	return rows;
}

module.exports = {
	LAYOUT: LAYOUT,
	isStoreDir: isStoreDir,
	readManifest: readManifest,
	resolveSectionAddress: resolveSectionAddress,
	indexRows: indexRows,
};
