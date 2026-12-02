"use strict";

const assert = require("assert");
const publish = require("./publish-release");

assert.strictEqual(publish.publishingAllowed("8.0.6"), true);
assert.strictEqual(publish.publishingAllowed("10.0.0-alpha.0"), false);
assert.strictEqual(publish.publishingAllowed("10.0.0-alpha"), false);
assert.strictEqual(publish.readVersion(), "10.0.0-alpha.0");

console.log("test-v10-publish-refuse.js ok");
