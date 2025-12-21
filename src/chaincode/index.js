/*
 * Project: CEMIS (Carbon and Environmental Modeling and Information System)
 * Author: CEMIS Dev Group
 * License: Apache License 2.0 with Commons Clause - Non-commercial use only
 */

'use strict';

const assetTransfer = require('./lib/assetTransfer');

module.exports.AssetTransfer = assetTransfer;
module.exports.contracts = [assetTransfer];
