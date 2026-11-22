import fs from 'node:fs';
import {runQuery} from './engine.mjs';
let result;
try { result = runQuery(JSON.parse(fs.readFileSync(0,'utf8'))); }
catch (error) { result = {error:'invalid_request'}; }
process.stdout.write(JSON.stringify(result)+'\n');
