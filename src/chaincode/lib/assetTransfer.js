/*
 * Project: CEMIS (Carbon and Environmental Modeling and Information System)
 * Author: CEMIS Dev Group
 * License: Apache License 2.0 with Commons Clause - Non-commercial use only
 */

'use strict';

const stringify = require('json-stringify-deterministic');
const sortKeysRecursive = require('sort-keys-recursive');
const { Contract } = require('fabric-contract-api');

class AssetTransfer extends Contract {

    // Initialize ledger
    async InitLedger(ctx) {
    }

    // ==================== Activity Data Management ====================

    // Create activity data
    async CreateActivity(ctx, id, department, name, dataBody) {
        if (!id) {
            throw new Error('Activity ID cannot be empty');
        }

        const exists = await this.ActivityExists(ctx, id);
        if (exists) {
            throw new Error(`Activity data ${id} already exists`);
        }

        const activity = {
            id,
            department,
            name,
            dataBody,
            docType: 'activity'
        };

        await ctx.stub.putState(id, Buffer.from(stringify(sortKeysRecursive(activity))));
        return JSON.stringify(activity);
    }

    // Read activity data
    async ReadActivity(ctx, id) {
        const activityJSON = await ctx.stub.getState(id);
        if (!activityJSON || activityJSON.length === 0) {
            throw new Error(`Activity data ${id} does not exist`);
        }
        return activityJSON.toString();
    }

    // Update activity data
    async UpdateActivity(ctx, id, department, name, dataBody) {
        const exists = await this.ActivityExists(ctx, id);
        if (!exists) {
            throw new Error(`Activity data ${id} does not exist`);
        }

        const updatedActivity = {
            id,
            department,
            name,
            dataBody,
            docType: 'activity'
        };

        await ctx.stub.putState(id, Buffer.from(stringify(sortKeysRecursive(updatedActivity))));
        return JSON.stringify(updatedActivity);
    }

    // Delete activity data
    async DeleteActivity(ctx, id) {
        const exists = await this.ActivityExists(ctx, id);
        if (!exists) {
            throw new Error(`Activity data ${id} does not exist`);
        }
        return ctx.stub.deleteState(id);
    }

    // Check if activity data exists
    async ActivityExists(ctx, id) {
        const activityJSON = await ctx.stub.getState(id);
        return activityJSON && activityJSON.length > 0;
    }

    // Get all activity data
    async GetAllActivities(ctx) {
        const queryString = {
            selector: {
                docType: 'activity'
            }
        };
        return await this.GetQueryResultForQueryString(ctx, JSON.stringify(queryString));
    }

    // ==================== Factor Data Management ====================

    // Create factor data
    async CreateFactor(ctx, id, source, generateTime, dataBody, additionalInfo) {
        if (!id) {
            throw new Error('Factor ID cannot be empty');
        }

        const exists = await this.FactorExists(ctx, id);
        if (exists) {
            throw new Error(`Factor data ${id} already exists`);
        }

        const factor = {
            id,
            source,
            generateTime,
            dataBody,
            additionalInfo,
            docType: 'factor'
        };

        await ctx.stub.putState(id, Buffer.from(stringify(sortKeysRecursive(factor))));
        return JSON.stringify(factor);
    }

    // Read factor data
    async ReadFactor(ctx, id) {
        const factorJSON = await ctx.stub.getState(id);
        if (!factorJSON || factorJSON.length === 0) {
            throw new Error(`Factor data ${id} does not exist`);
        }
        return factorJSON.toString();
    }

    // Update factor data
    async UpdateFactor(ctx, id, source, generateTime, dataBody, additionalInfo) {
        const exists = await this.FactorExists(ctx, id);
        if (!exists) {
            throw new Error(`Factor data ${id} does not exist`);
        }

        const updatedFactor = {
            id,
            source,
            generateTime,
            dataBody,
            additionalInfo,
            docType: 'factor'
        };

        await ctx.stub.putState(id, Buffer.from(stringify(sortKeysRecursive(updatedFactor))));
        return JSON.stringify(updatedFactor);
    }

    // Delete factor data
    async DeleteFactor(ctx, id) {
        const exists = await this.FactorExists(ctx, id);
        if (!exists) {
            throw new Error(`Factor data ${id} does not exist`);
        }
        return ctx.stub.deleteState(id);
    }

    // Check if factor data exists
    async FactorExists(ctx, id) {
        const factorJSON = await ctx.stub.getState(id);
        return factorJSON && factorJSON.length > 0;
    }

    // Get all factor data
    async GetAllFactors(ctx) {
        const queryString = {
            selector: {
                docType: 'factor'
            }
        };
        return await this.GetQueryResultForQueryString(ctx, JSON.stringify(queryString));
    }

    // ==================== Emission Data Management ====================

    // Create emission data
    async CreateEmission(ctx, id, activityId, factorId, year, month, day, country, province, city, district, dataBody, additionalInfo) {
        if (!id) {
            throw new Error('Emission ID cannot be empty');
        }

        const exists = await this.EmissionExists(ctx, id);
        if (exists) {
            throw new Error(`Emission data ${id} already exists`);
        }

        const emission = {
            id,
            activityId,
            factorId,
            year,
            month,
            day,
            country,
            province,
            city,
            district,
            dataBody,
            additionalInfo,
            docType: 'emission'
        };

        await ctx.stub.putState(id, Buffer.from(stringify(sortKeysRecursive(emission))));
        return JSON.stringify(emission);
    }

    // Read emission data
    async ReadEmission(ctx, id) {
        const emissionJSON = await ctx.stub.getState(id);
        if (!emissionJSON || emissionJSON.length === 0) {
            throw new Error(`Emission data ${id} does not exist`);
        }
        return emissionJSON.toString();
    }

    // Update emission data
    async UpdateEmission(ctx, id, activityId, factorId, year, month, day, country, province, city, district, dataBody, additionalInfo) {
        const exists = await this.EmissionExists(ctx, id);
        if (!exists) {
            throw new Error(`Emission data ${id} does not exist`);
        }

        const updatedEmission = {
            id,
            activityId,
            factorId,
            year,
            month,
            day,
            country,
            province,
            city,
            district,
            dataBody,
            additionalInfo,
            docType: 'emission'
        };

        await ctx.stub.putState(id, Buffer.from(stringify(sortKeysRecursive(updatedEmission))));
        return JSON.stringify(updatedEmission);
    }

    // Delete emission data
    async DeleteEmission(ctx, id) {
        const exists = await this.EmissionExists(ctx, id);
        if (!exists) {
            throw new Error(`Emission data ${id} does not exist`);
        }
        return ctx.stub.deleteState(id);
    }

    // Check if emission data exists
    async EmissionExists(ctx, id) {
        const emissionJSON = await ctx.stub.getState(id);
        return emissionJSON && emissionJSON.length > 0;
    }

    // Get all emission data
    async GetAllEmissions(ctx) {
        const queryString = {
            selector: {
                docType: 'emission'
            }
        };
        return await this.GetQueryResultForQueryString(ctx, JSON.stringify(queryString));
    }

    // ==================== Generic Methods ====================

    // Get history by ID
    async GetHistoryForId(ctx, id) {
        let resultsIterator = await ctx.stub.getHistoryForKey(id);
        let results = await this._GetAllResults(resultsIterator, true);

        return JSON.stringify(results);
    }

    // Generic query method
    async GetQueryResultForQueryString(ctx, queryString) {
        let resultsIterator = await ctx.stub.getQueryResult(queryString);
        let results = await this._GetAllResults(resultsIterator, false);

        return JSON.stringify(results);
    }

    // Paginated query
    async QueryWithPagination(ctx, queryString, pageSize, bookmark) {
        const { iterator, metadata } = await ctx.stub.getQueryResultWithPagination(queryString, parseInt(pageSize), bookmark);
        let results = {};

        results.results = await this._GetAllResults(iterator, false);
        results.metadata = metadata;

        return JSON.stringify(results);
    }

    // Query by owner
    async QueryByOwner(ctx, owner, docType) {
        let queryString = {
            selector: {
                docType: docType,
                owner: owner
            }
        };
        return await this.GetQueryResultForQueryString(ctx, JSON.stringify(queryString));
    }

    // Get data by range
    async GetDataByRange(ctx, startKey, endKey) {
        let resultsIterator = await ctx.stub.getStateByRange(startKey, endKey);
        let results = await this._GetAllResults(resultsIterator, false);

        return JSON.stringify(results);
    }

    // Get data by range with pagination
    async GetDataByRangeWithPagination(ctx, startKey, endKey, pageSize, bookmark) {
        const { iterator, metadata } = await ctx.stub.getStateByRangeWithPagination(startKey, endKey, parseInt(pageSize), bookmark);
        let results = {};

        results.results = await this._GetAllResults(iterator, false);
        results.metadata = metadata;

        return JSON.stringify(results);
    }

    // Internal helper method: process iterator results
    async _GetAllResults(iterator, isHistory) {
        let allResults = [];
        let res = await iterator.next();
        while (!res.done) {
            if (res.value && res.value.value.toString()) {
                let jsonRes = {};
                if (isHistory && isHistory === true) {
                    jsonRes.TxId = res.value.txId;
                    jsonRes.Timestamp = res.value.timestamp;
                    try {
                        jsonRes.Value = JSON.parse(res.value.value.toString('utf8'));
                    } catch (err) {
                        console.log(err);
                        jsonRes.Value = res.value.value.toString('utf8');
                    }
                } else {
                    jsonRes.Key = res.value.key;
                    try {
                        jsonRes.Record = JSON.parse(res.value.value.toString('utf8'));
                    } catch (err) {
                        console.log(err);
                        jsonRes.Record = res.value.value.toString('utf8');
                    }
                }
                allResults.push(jsonRes);
            }
            res = await iterator.next();
        }
        iterator.close();
        return allResults;
    }
}

module.exports = AssetTransfer;