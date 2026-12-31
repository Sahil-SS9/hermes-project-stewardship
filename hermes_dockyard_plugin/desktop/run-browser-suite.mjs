// Runs every desktop test with a disposable real backend available to the
// formerly external-host tests. Other tests retain their own labelled fixtures.
import {buildBundle} from './browser-harness.mjs';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath, pathToFileURL} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
const repo=path.resolve(here,'../..');
const {makeTestStateRoot,stateEnv,disposeTestState}=await import('./test-state-guard.mjs');
const testRoot=makeTestStateRoot('hps-desktop-suite-');
const testEnv=stateEnv(testRoot);
const testPython=path.join(repo,'.venv/bin/python');
const isolatedPythonEnv={...testEnv, STEWARD_TEST_PYTHON:testPython, HPS_BROWSER_STATE_ROOT:testRoot};

process.env.HPS_NODE_TEST_STATE_ROOT = testRoot;
const {outDir,bundle}=buildBundle(true);
const port=Number(process.env.HPS_BROWSER_PORT || 19652);
const base=`http://127.0.0.1:${port}`;
// Refuse to run against a server we did not start: a stale backend on the
// port would answer the health check and silently receive every test call.
{let taken=false;try{taken=(await fetch(base+'/health')).ok;}catch{} if(taken){console.error(`PORT_IN_USE: ${base} already answers /health; stop the stale backend first`);process.exit(2);}}
// The backend's Hermes home, board and database are all in a folder made for this run; it deletes the folder when it stops.
const state=fs.mkdtempSync(path.join(testRoot,'hps-browser-backend-'));
const database=path.join(state,'dockyard.db');
const server=spawn(path.join(repo,'.venv/bin/python'),[path.join(here,'disposable-backend.py')],{env:{...isolatedPythonEnv,HERMES_HOME:state,HERMES_KANBAN_HOME:state,DOCKYARD_PLUGIN_DB:database,STEWARD_DB_PATH:database,HERMES_DASHBOARD_SESSION_TOKEN:'demo-session-token',HPS_BROWSER_PORT:String(port),HPS_BROWSER_BUNDLE:bundle,HPS_CANVAS_PROVIDER:process.env.HPS_CANVAS_PROVIDER || 'fake'},stdio:'inherit'});
try {
 for(let n=0;;n++){try {if((await fetch(base+'/health')).ok)break;}catch{} if(n>100)throw Error('backend not ready');await new Promise(r=>setTimeout(r,100));}
 console.log('DISPOSABLE_BACKEND',await (await fetch(base+'/health')).json());
 const files=process.argv.slice(2).length ? process.argv.slice(2) : fs.readdirSync(here).filter(f=>f.endsWith('.test.mjs')).map(f=>path.join(here,f));
 // Every file starts with nothing remembered (test-support/fresh-scope.mjs).
 const freshScope=pathToFileURL(path.join(here,'test-support','fresh-scope.mjs')).href;
 // HPS_BROWSER_LOG=<file>: also write the full report there. The gate runs this
 // suite inside `hermes verify`, which keeps only the last 2,000 characters, so
 // a failure early in the run lost its reason (repro-live.test.mjs, 06/10).
 const fullReport=process.env.HPS_BROWSER_LOG ? ['--test-reporter=spec','--test-reporter-destination=stdout','--test-reporter=spec',`--test-reporter-destination=${process.env.HPS_BROWSER_LOG}`] : [];
 const child=spawn(process.execPath,['--import',freshScope,'--test','--test-concurrency=1',...fullReport,...files],{cwd:repo,env:{...testEnv,STEWARD_DESKTOP_URL:base+'/desktop',STEWARD_API_URL:base+'/api/plugins/hermes-project-stewardship'},stdio:'inherit'});
 const [code]=await once(child,'exit');
 // The practice server refuses and records every attempt to go online
 // (tests/offline_guard.py); one attempt fails the run, even if every test passed.
 const refusals=(await (await fetch(base+'/health')).json()).offline_refusals;
 if(!Array.isArray(refusals)) throw Error('practice server did not report offline_refusals');
 if(refusals.length) console.error('OFFLINE_GUARD: the practice server tried to go online (refused):',refusals.slice(0,5));
 process.exitCode=refusals.length ? 1 : code;
} finally {
 // Only wait for an exit that has not already happened, and never forever:
 // awaiting 'exit' on an already-exited child hangs the runner.
 if(server.exitCode===null && server.signalCode===null){
  const exited=once(server,'exit');
  server.kill('SIGTERM');
  const t=setTimeout(()=>{if(server.exitCode===null && server.signalCode===null)server.kill('SIGKILL');},5000);
  await exited; clearTimeout(t);
 }
 fs.rmSync(outDir,{recursive:true,force:true});disposeTestState(testRoot);
}
