"use strict";

var crypto = require("crypto");
var fs = require("fs");
var os = require("os");
var path = require("path");

var LICENSE_URL = "";
var GRACE_SECONDS = 3 * 24 * 60 * 60;

function v10Home() {
	if (process.env.MASONJAR_V10_HOME) {
		return process.env.MASONJAR_V10_HOME;
	}
	return path.join(os.homedir(), ".masonjar-v10");
}

function canonical(value) {
	return JSON.stringify(sortValue(value));
}

function sortValue(value) {
	if (Array.isArray(value)) {
		return value.map(sortValue);
	}
	if (value && typeof value === "object") {
		var out = {};
		Object.keys(value)
			.sort()
			.forEach(function (key) {
				out[key] = sortValue(value[key]);
			});
		return out;
	}
	return value;
}

function publicKeyBytes() {
	if (process.env.MASONJAR_V10_PUBLIC_KEY_HEX) {
		return Buffer.from(process.env.MASONJAR_V10_PUBLIC_KEY_HEX, "hex");
	}
	var file = path.join(__dirname, "..", "py", "v10_public_key.hex");
	return Buffer.from(fs.readFileSync(file, "utf8").trim(), "hex");
}

function verifyGrantDocument(document) {
	if (!document || !document.payload || !document.signature) {
		throw new Error("v10 grant required");
	}
	var key = crypto.createPublicKey({
		key: Buffer.concat([
			Buffer.from("302a300506032b6570032100", "hex"),
			publicKeyBytes(),
		]),
		format: "der",
		type: "spki",
	});
	var ok = crypto.verify(
		null,
		Buffer.from(canonical(document.payload)),
		key,
		Buffer.from(document.signature, "base64"),
	);
	if (!ok) {
		throw new Error("v10 grant signature rejected");
	}
	return document.payload;
}

function loadCache() {
	var file = path.join(v10Home(), "grant.json");
	if (!fs.existsSync(file)) {
		return null;
	}
	return JSON.parse(fs.readFileSync(file, "utf8"));
}

function assertCanRunJob() {
	var document = loadCache();
	if (!document) {
		throw new Error("the grant is missing");
	}
	var payload = verifyGrantDocument(document);
	var installFile = path.join(v10Home(), "install_id");
	var installId = "";
	if (fs.existsSync(installFile)) {
		installId = fs.readFileSync(installFile, "utf8").trim();
	}
	if (!payload.install_id || payload.install_id !== installId) {
		throw new Error("v10 grant install id rejected");
	}
	var now = Date.now() / 1000;
	var exp = Number(payload.exp || 0);
	var grace = Number(payload.grace_seconds || GRACE_SECONDS);
	var cachedAt = Number(document.cached_at || 0);
	if (now <= exp) {
		return payload;
	}
	if (now <= cachedAt + grace && now <= exp + grace) {
		return payload;
	}
	throw new Error("v10 grant expired");
}

function jobNeedsGrant(args) {
	var blob = JSON.stringify(args || []);
	if (blob.indexOf(".v10zarr") >= 0 || blob.indexOf("masonjar_v10") >= 0) {
		return true;
	}
	var list = args || [];
	for (var i = 0; i < list.length; i++) {
		if (layoutOfPath(list[i]) === "masonjar_v10") {
			return true;
		}
	}
	return false;
}

function layoutOfPath(value) {
	if (typeof value !== "string" || (value.indexOf("/") < 0 && value.indexOf("\\") < 0)) {
		return "";
	}
	var dir = value;
	for (var hop = 0; hop < 8; hop++) {
		var parent = path.dirname(dir);
		if (!parent || parent === dir) {
			break;
		}
		dir = parent;
		var names;
		try {
			names = fs.readdirSync(dir);
		} catch (_err) {
			continue;
		}
		for (var n = 0; n < names.length; n++) {
			if (!names[n].endsWith(".masonjar") || names[n] === ".masonjar") {
				continue;
			}
			try {
				var doc = JSON.parse(fs.readFileSync(path.join(dir, names[n]), "utf8"));
				if (doc && doc.layout) {
					return doc.layout;
				}
			} catch (_read) {
				/* next */
			}
		}
	}
	return "";
}

module.exports = {
	LICENSE_URL: LICENSE_URL,
	v10Home: v10Home,
	canonical: canonical,
	verifyGrantDocument: verifyGrantDocument,
	assertCanRunJob: assertCanRunJob,
	jobNeedsGrant: jobNeedsGrant,
	layoutOfPath: layoutOfPath,
};
