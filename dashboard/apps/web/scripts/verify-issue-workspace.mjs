import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {createServer} from 'node:net';
import {createWriteStream} from 'node:fs';
import {readFile,mkdir,mkdtemp,rm,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {browser,until} from './device-sign-in-browser.mjs';

const option=(name)=>{const i=process.argv.indexOf(name);if(i<0)return null;if(!process.argv[i+1]||process.argv[i+1].startsWith('--'))throw new Error('Missing '+name+' value');return process.argv[i+1];};
const repo=fileURLToPath(new URL('../../../../',import.meta.url)).replace(/\/$/,'');
const temporary=await mkdtemp(join(tmpdir(),'factory-issue-workspace-'));
const output=option('--screenshots')?resolve(option('--screenshots')):join(temporary,'screenshots');
const nextEnvPath=repo+'/dashboard/apps/web/next-env.d.ts';
const originalNextEnv=await readFile(nextEnvPath);
await mkdir(output,{recursive:true});
const reservation=createServer();reservation.listen(0,'127.0.0.1');await once(reservation,'listening');
const port=reservation.address().port;await new Promise(resolve=>reservation.close(resolve));
const log=createWriteStream(join(temporary,'next.log'));
await once(log,'open');
const server=spawn(process.execPath,[repo+'/dashboard/apps/web/node_modules/next/dist/bin/next','dev','--hostname','127.0.0.1','--port',String(port)],{
  cwd:repo+'/dashboard/apps/web',detached:true,
  env:{PATH:process.env.PATH,HOME:process.env.HOME,NODE_ENV:'development',NEXT_TELEMETRY_DISABLED:'1',
    WEB_UI_USERNAME:'ui-fixture',WEB_UI_PASSWORD:'synthetic-ui-fixture',SANDBOX_CONTROL_PLANE_URL:'http://127.0.0.1:9',APPS_BASE_DOMAIN:'example.test'},
  stdio:['ignore',log,log],
});
let b;
const calls=[];
const issueFor=(number,repoName)=>({
  repo:repoName,number,
  title:number===12?'Add a verification workspace':number===5?'Closed prerequisite':number===7?'External dependency':'Issue',
  body:number===12
    ?'## Verification\n\nThis Issue needs an **internal** page with a [link](https://example.test).\n\n- Reads only this Issue\n- Keeps the graph snapshot'
    :number===5?'The prerequisite was closed after the dependency was recorded.':'Context from another repository.',
  state:number===5?'closed':'open',
  labels:number===12?['ready-for-agent','dashboard']:number===5?['historical']:['context'],
  url:`https://github.com/${repoName}/issues/${number}`,
  updated_at:'2026-12-06T12:00:00Z',
  fingerprint:`fingerprint-${repoName}-${number}`,
  blocked_by:number===12?[{repo:'org/repo',number:5,title:'Closed prerequisite',url:'https://github.com/org/repo/issues/5',state:'closed'}]:[],
  blocking:number===12?[{repo:'org/other',number:7,title:'External dependency',url:'https://github.com/org/other/issues/7',state:'open'}]:[],
  dependencies_known:true,dependency_error:null,fetched_at:'2026-12-07T01:02:03Z',
});
let verificationSession=null;
let verificationPolls=0;
const verificationSessionFor=(status='queued',withFindings=false)=>({
  id:'a'.repeat(32),repo:'org/repo',number:12,state:status,
  issue_version:{title:'Add a verification workspace',body:'## Verification\n\nThis Issue needs an **internal** page with a [link](https://example.test).',labels:['ready-for-agent','dashboard'],fingerprint:'fingerprint-org/repo-12',updated_at:'2026-12-06T12:00:00Z'},
  baseline:{ref:'refs/heads/main',commit:'abcdef1234567890abcdef1234567890abcdef12',verified_at:'2026-12-07T02:03:04Z'},
  model:{provider:'codex',sign_in_id:'sign-in-codex',model:'gpt-6.2-sol',options:{reasoningEffort:'low'}},
  findings:withFindings?{
    recommendation:'valid',
    summary:'The workspace route and Issue page still match the current Automations code.',
    evidence:[
      {file:'dashboard/apps/web/app/automations/issues/[number]/page.tsx',lines:'1-16',code:'return <IssueWorkspacePage repo={repo} number={number} />;',note:'The internal Issue route already exists.'},
      {file:'dashboard/apps/web/components/issue-workspace-page.tsx',lines:'80-120',note:'The page loads only the selected Issue and its retained graph.'},
    ],
    proposed_title:null,proposed_body:null,close_comment:null,questions:[],
  }:null,
  questions:[],
  image_digest:'sha256:'+'a'.repeat(64),
  error:null,failure_stage:null,
  created_at:'2026-12-07T01:00:00Z',updated_at:'2026-12-07T01:00:00Z',
  claimed_at:status==='queued'?null:'2026-12-07T01:00:01Z',
  verified_at:withFindings?'2026-12-07T03:04:05Z':null,
  finished_at:withFindings?'2026-12-07T03:04:05Z':null,
  deadline_at:'2026-12-07T02:30:00Z',
});
const graph={
  repo:'org/repo',
  nodes:[
    {key:'org/repo#12',repo:'org/repo',number:12,title:'Add a verification workspace',url:'https://github.com/org/repo/issues/12',state:'open',ready:true,blocked:false,context:false,in_cycle:false},
    {key:'org/repo#5',repo:'org/repo',number:5,title:'Closed prerequisite',url:'https://github.com/org/repo/issues/5',state:'closed',ready:false,blocked:false,context:true,in_cycle:false},
    {key:'org/other#7',repo:'org/other',number:7,title:'External dependency',url:'https://github.com/org/other/issues/7',state:'open',ready:false,blocked:false,context:true,in_cycle:false},
  ],
  edges:[
    {blocker:'org/repo#5',dependent:'org/repo#12',in_cycle:false},
    {blocker:'org/other#7',dependent:'org/repo#12',in_cycle:false},
  ],
  cycles:[],
  mermaid:[
    'flowchart LR',
    '  n0["#12 Add a verification workspace<br/><small>ready-for-agent - no open blockers</small>"]',
    '  n1["#5 Closed prerequisite<br/><small>context - closed</small>"]',
    '  n2["#7 External dependency<br/><small>context - org/other</small>"]',
    '  n1 --> n0',
    '  n2 --> n0',
    '  classDef context stroke-dasharray: 5 5,fill:#f8fafc,stroke:#94a3b8,color:#475569;',
    '  class n1,n2 context',
    '  click n0 "/automations/issues/12?repo=org%2Frepo" "Open Issue #12" _self',
    '  click n1 "/automations/issues/5?repo=org%2Frepo" "Open Issue #5" _self',
    '  click n2 "/automations/issues/7?repo=org%2Fother" "Open Issue #7" _self',
  ].join('\n'),
  open_issues:1,
  refreshed_at:'2026-12-01T12:00:00Z',
};
const issueCalls=()=>calls.filter(c=>c.path==='/api/issue-workspace/issue').length;
const graphReads=()=>calls.filter(c=>c.path==='/api/automation-issue-graph').length;
const graphRefreshes=()=>calls.filter(c=>c.path==='/api/automation-issue-graph/refresh').length;
const inboxFetches=()=>calls.filter(c=>c.path==='/api/automation-issues').length;
try {
  await until(async()=>{try{return (await fetch(`http://127.0.0.1:${port}/api/health`)).ok;}catch{return false;}},'Next dev server',30000);
  b=await browser(option('--browser') ?? 'chromium');
  await b.call('Network.enable');
  await b.call('Network.setExtraHTTPHeaders',{headers:{Authorization:'Basic '+Buffer.from('ui-fixture:synthetic-ui-fixture').toString('base64')}});
  b.on('Fetch.requestPaused',async event=>{
    const url=new URL(event.request.url),method=event.request.method;
    calls.push({path:url.pathname,method,query:url.search});
    let status=200,result;
    if(url.pathname==='/api/settings') result={writing_model:'fixture',default_repository:null,org:'org',work_on_issues_template:'',work_on_issues_default:'',issue_improvement_prompt:'',issue_improvement_default:'',updated_at:null,options:[]};
    else if(url.pathname==='/api/github/repos') result={org:'org',refreshed_at:'2026-12-01T00:00:00Z',repos:[
      {full_name:'org/repo',name:'repo',owner:'org',private:false,default_branch:'main',description:null,updated_at:null,html_url:null},
      {full_name:'org/other',name:'other',owner:'org',private:false,default_branch:'main',description:null,updated_at:null,html_url:null},
    ]};
    else if(url.pathname==='/api/automation-issue-graph'&&method==='GET') result={repo:'org/repo',graph:url.searchParams.get('repo')==='org/repo'?graph:null};
    else if(url.pathname==='/api/automation-issue-graph/refresh') {status=500;result={detail:'The synthetic graph must not refresh from the issue page.'};}
    else if(url.pathname==='/api/automation-issue-graph') {status=500;result={detail:'The synthetic graph must not refresh from the issue page.'};}
    else if(url.pathname==='/api/automation-repository-settings') result={repo:url.searchParams.get('repo')??'org/repo',task:null};
    else if(url.pathname==='/api/issue-workspace/sessions'&&method==='GET') result=(verificationSession&&url.searchParams.get('repo')==='org/repo'&&Number(url.searchParams.get('number'))===12)?verificationSession:null;
    else if(url.pathname==='/api/issue-workspace/sessions'&&method==='POST') {
      const body=JSON.parse(event.request.postData??'{}');
      verificationSession=verificationSessionFor('queued');
      verificationSession.model=body.model;
      verificationPolls=0;
      result=verificationSession;
    }
    else if(url.pathname.startsWith('/api/issue-workspace/sessions/')&&url.pathname.endsWith('/progress')) {
      verificationPolls+=1;
      verificationSession=verificationSessionFor(verificationPolls<3?'verifying':'ready',verificationPolls>=3);
      result={session:verificationSession,run:null,publication:null};
    }
    else if(url.pathname.startsWith('/api/issue-workspace/sessions/')) result=verificationSession;
    else if(url.pathname==='/api/issue-workspace/issue') {
      const number=Number(url.searchParams.get('number')),repoName=url.searchParams.get('repo');
      if(number===404){status=404;result={detail:`Issue #404 was not found in ${repoName}.`};}
      else if(number===403){status=403;result={detail:`GitHub did not allow reading Issue #403 in ${repoName}.`};}
      else result=issueFor(number,repoName);
    }
    else if(url.pathname==='/api/automations') result={tasks:[],runs:[],next_runs:{},models:[]};
    else if(url.pathname==='/api/automations/credentials') result={credentials:[]};
    else if(url.pathname==='/api/host-sign-ins') result={sign_ins:[{id:'sign-in-codex',name:'Codex Fixture',provider:'codex',ready:true,account:'fixture@example.test',busy:false,detail:null}]};
    else if(url.pathname==='/api/antigravity-admin') result={accounts:[]};
    else if(url.pathname==='/api/host-config') result={settings:[],credentials:[]};
    else if(url.pathname==='/api/host-config/tools') result={tools:[],available:false};
    else if(url.pathname==='/api/decisions') result={decisions:[]};
    else {status=503;result={detail:'Unavailable in isolated browser verification.'};}
    try {
      await b.call('Fetch.fulfillRequest',{requestId:event.requestId,responseCode:status,responseHeaders:[{name:'content-type',value:'application/json'}],body:Buffer.from(JSON.stringify(result)).toString('base64')});
    } catch(error) {
      if(!error.message.includes('Invalid InterceptionId')) throw error;
    }
  });
  await b.call('Fetch.enable',{patterns:[{urlPattern:'*/api/*',requestStage:'Request'}]});
  const navigate=async path=>{
    await b.call('Page.navigate',{url:`http://127.0.0.1:${port}${path}`});
    await until(()=>b.evaluate(`location.pathname===${JSON.stringify(path.split('?')[0])}`),'navigation to '+path,40000);
  };
  const captured=[];
  const capture=async(name,{mobile=false,selector=null}={})=>{
    const [width,height]=mobile?[390,844]:[1440,1000];
    await b.call('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile});
    await b.evaluate(`(()=>{scrollTo({top:0,left:0,behavior:'instant'});document.querySelectorAll('nextjs-portal').forEach(el=>el.style.display='none');})()`);
    await b.evaluate(`new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))`);
    let clip;
    if(selector) clip=await b.evaluate(`(()=>{const r=document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();return {x:r.x+scrollX,y:r.y+scrollY,width:Math.min(r.width,${width}),height:Math.min(r.height,${height}),scale:1};})()`);
    const file=`${output}/${name}.png`;
    await b.screenshot(file,clip);
    captured.push(file);
    return file;
  };
  const text=async value=>b.evaluate(`document.body.innerText.includes(${JSON.stringify(value)})`);
  const pathIs=async path=>{try{return await b.evaluate(`location.pathname===${JSON.stringify(path)}`);}catch{return false;}};

  await navigate('/automations?repo=org%2Frepo');
  await until(()=>b.evaluate(`Boolean(document.querySelector('svg a[href*="/automations/issues/12"]'))`),'internal SVG anchor',40000);
  await until(()=>b.evaluate(`[...document.querySelectorAll('select')].some(s=>s.value==='org/repo')`),'repository seeded from query');
  await capture('graph-desktop');
  await capture('graph-mobile',{mobile:true});
  await b.call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await b.evaluate(`document.querySelector('svg a[href*="/automations/issues/12"]').scrollIntoView({block:'center'})`);
  await b.evaluate(`new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))`);
  const anchorState=await b.evaluate(`(()=>{
    const a=document.querySelector('svg a[href*="/automations/issues/12"]');
    a.focus();
    return {href:a.getAttribute('href'),target:a.getAttribute('target'),tabindex:a.getAttribute('tabindex'),focused:document.activeElement===a};
  })()`);
  assert.equal(anchorState.href,'/automations/issues/12?repo=org%2Frepo');
  assert.equal(anchorState.target,'_self');
  assert.equal(anchorState.tabindex,'0');
  assert.equal(anchorState.focused,true,'SVG anchor is keyboard focusable');
  const nodeList=await b.evaluate(`(()=>{const nav=document.querySelector('nav[aria-label="Issue graph navigation"]');return Boolean(nav&&nav.querySelector('a[href="/automations/issues/7?repo=org%2Fother"]'));})()`);
  assert.equal(nodeList,true,'accessible node list covers external context');
  await b.call('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13});
  await b.call('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,nativeVirtualKeyCode:13});
  await until(()=>pathIs('/automations/issues/12'),'SVG node navigates with the keyboard',40000);
  await until(()=>b.evaluate(`document.body.innerText.includes('Add a verification workspace')`),'issue page rendered after keyboard activation',40000);
  await b.evaluate(`(()=>{const a=[...document.querySelectorAll('a')].find(a=>a.textContent.includes('Back to graph'));a.click();})()`);
  await until(()=>pathIs('/automations'),'Back to graph after keyboard activation');
  await until(()=>b.evaluate(`Boolean(document.querySelector('svg a[href*="/automations/issues/12"]'))`),'graph restored for mouse activation',40000);
  await b.call('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
  await b.evaluate(`(()=>{const a=document.querySelector('svg a[href*="/automations/issues/12"]');a.scrollIntoView({block:'center'});return new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));})()`);
  const rect=await b.evaluate(`(()=>{const r=document.querySelector('svg a[href*="/automations/issues/12"]').getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()`);
  await b.call('Input.dispatchMouseEvent',{type:'mousePressed',x:rect.x,y:rect.y,button:'left',clickCount:1});
  await b.call('Input.dispatchMouseEvent',{type:'mouseReleased',x:rect.x,y:rect.y,button:'left',clickCount:1});
  await until(()=>pathIs('/automations/issues/12'),'SVG node navigates internally',40000);
  await until(()=>text('Add a verification workspace'),'issue page rendered after SVG click',40000);
  assert.equal(await b.evaluate(`new URLSearchParams(location.search).get('repo')`),'org/repo');
  assert.equal(await text('Issue read:'),true);
  assert.equal(await text('Graph snapshot:'),true);
  assert.equal(await text('Blocked by'),true);
  assert.equal(await text('Blocking'),true);
  assert.equal(await text('Open on GitHub'),true);
  await capture('issue-desktop',{selector:'main'});
  await capture('issue-mobile',{mobile:true,selector:'main'});
  await until(()=>b.evaluate(`[...document.querySelectorAll('select')].some(s=>s.value==='sign-in-codex')`),'verification Sign-in is selectable',40000);
  assert.equal(await text('Verify Issue'),true);
  await b.evaluate(`[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Verify Issue')).click()`);
  await until(()=>text('Verifying'),'verification session reports verifying',40000);
  await capture('verification-starting-desktop',{selector:'main'});
  await until(()=>text('Findings ready'),'verification findings arrive',40000);
  assert.equal(await text('The workspace route and Issue page still match'),true);
  assert.equal(await text('abcdef123456'),true);
  assert.equal(await text('dashboard/apps/web/app/automations/issues/[number]/page.tsx:1-16'),true);
  assert.equal(await text('Recommended answer'),false);
  assert.equal(await text('Custom Answer'),false);
  await capture('verification-findings-desktop',{selector:'main'});
  await capture('verification-findings-mobile',{mobile:true,selector:'main'});
  const verificationPosts=()=>calls.filter(c=>c.method==='POST'&&c.path==='/api/issue-workspace/sessions').length;
  assert.equal(verificationPosts(),1,'starting verification posts exactly one session');
  const sessionReads=()=>calls.filter(c=>c.method==='GET'&&c.path==='/api/issue-workspace/sessions').length;
  const beforeReload=sessionReads();
  await b.call('Page.reload');
  await until(()=>sessionReads()>beforeReload,'reloaded page reads the saved session',40000);
  await until(()=>text('The workspace route and Issue page still match'),'findings survive reload',40000);
  assert.equal(await text('Findings ready'),true);
  assert.equal(await text('abcdef123456'),true);
  await capture('verification-reloaded-desktop',{selector:'main'});
  const beforeRefresh={issues:issueCalls(),graph:graphReads(),refresh:graphRefreshes(),inbox:inboxFetches()};
  await b.evaluate(`[...document.querySelectorAll('button')].find(b=>b.textContent.includes('Refresh issue')).click()`);
  await until(()=>issueCalls()===beforeRefresh.issues+1,'manual refresh re-reads the Issue');
  await until(async()=>!(await b.evaluate(`[...document.querySelectorAll('button')].some(b=>b.textContent.includes('Loading…'))`)),'refresh finished');
  assert.equal(graphReads(),beforeRefresh.graph,'Refresh issue does not read the graph again');
  assert.equal(graphRefreshes(),beforeRefresh.refresh,'Refresh issue never refreshes the graph');
  assert.equal(inboxFetches(),beforeRefresh.inbox,'Refresh issue never fetches the Inbox');
  await b.evaluate(`(()=>{const a=[...document.querySelectorAll('a')].find(a=>a.textContent.includes('Back to graph'));a.click();})()`);
  await until(()=>pathIs('/automations'),'Back to graph');
  await until(()=>b.evaluate(`[...document.querySelectorAll('select')].some(s=>s.value==='org/repo')`),'Back to graph restores repository');
  await until(()=>b.evaluate(`Boolean(document.querySelector('section[aria-label="Issue dependency graph"]'))`),'retained graph panel');
  assert.equal(inboxFetches(),0,'Back to graph does not fetch Inbox issues');
  assert.equal(graphRefreshes(),0,'Back to graph does not refresh the graph');

  await navigate('/automations/issues/5?repo=org%2Frepo');
  await until(()=>text('Closed prerequisite'),'closed issue detail');
  assert.equal(await text('closed'),true);
  await capture('closed-issue-desktop',{selector:'main'});
  await navigate('/automations/issues/7?repo=org%2Fother');
  await until(()=>text('External dependency'),'cross-repository issue detail');
  assert.equal(await text('org/other · Issue #7'),true);
  await capture('cross-repository-mobile',{mobile:true,selector:'main'});

  await navigate('/automations/issues/404?repo=org%2Frepo');
  await until(()=>b.evaluate(`Boolean(document.querySelector('[role="alert"]'))`),'not-found alert');
  assert.equal(await text('Issue #404 was not found in org/repo.'),true);
  assert.equal(await pathIs('/automations/issues/404'),true,'missing Issue never redirects');
  assert.equal(await b.evaluate(`Boolean(document.querySelector('a[href="https://github.com/org/repo/issues/404"]'))`),true,'explicit GitHub link');
  await capture('error-desktop',{selector:'main'});
  await capture('error-mobile',{mobile:true,selector:'main'});

  await navigate('/automations/issues/403?repo=org%2Frepo');
  await until(()=>b.evaluate(`Boolean(document.querySelector('[role="alert"]'))`),'access-denied alert');
  assert.equal(await text('GitHub did not allow reading Issue #403 in org/repo.'),true);
  assert.equal(await pathIs('/automations/issues/403'),true,'access error never redirects');
  await capture('access-denied-desktop',{selector:'main'});

  console.log(JSON.stringify({result:'passed',checks:[
    'SVG node anchor uses the internal Issue URL and _self',
    'SVG node anchor is keyboard focusable and the node list covers external context',
    'keyboard Enter on the focused SVG node navigates inside the dashboard',
    'mouse selection of the SVG node navigates inside the dashboard',
    'Back to graph restores the query repository without fetching Inbox issues or refreshing the graph',
    'manual Refresh issue re-reads only the Issue',
    'closed and cross-repository Issue pages render',
    'not-found and access-denied states stay in the dashboard with explicit GitHub links',
    'verification start, findings, and reload states render with recorded Issue version, main commit, evidence, and no answer controls',
    'desktop and mobile screenshots captured',
  ],screenshots:captured,apiCalls:calls.length,issueReads:issueCalls(),graphReads:graphReads(),graphRefreshes:graphRefreshes(),inboxFetches:inboxFetches()}));
} finally {
  if(b) await b.close();
  if(server.exitCode===null) {const ended=once(server,'exit');process.kill(-server.pid,'SIGTERM');await ended;}
  log.end();
  await writeFile(nextEnvPath,originalNextEnv);
  await rm(temporary,{recursive:true,force:true,maxRetries:3});
}
