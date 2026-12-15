import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtemp, writeFile, rm } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
// Import from the clean installed consumer, not source dist.
const { AgntiaClient, AgntiaError } = await import(process.env.VIDEO_CONSUMER_MODULE || '@agntia/video');
const root = await mkdtemp(join(tmpdir(), 'video-governed-'));
const token = 'fixture-only-local-executor-token-123';
const socket = createServer();
await new Promise(resolve => socket.listen(0,'127.0.0.1',resolve));
const port = socket.address().port;
await new Promise(resolve => socket.close(resolve));
const server = spawn(process.env.PYTHON || 'python',['-m','uvicorn','agntia.app:app','--host','127.0.0.1','--port',String(port)],{
  env:{...process.env, AGNTIA_PARENT_EXECUTOR:'1', AGNTIA_DATA_DIR:join(root,'data'), AGNTIA_INBOX_DIR:join(root,'inbox'), AGNTIA_ACCESS_TOKEN:token,
    DEEPSEEK_API_KEY:'',GEMINI_API_KEY:'',ELEVENLABS_API_KEY:'',ANAM_API_KEY:''},
  stdio:['ignore','pipe','pipe']
});
let logs=''; server.stdout.on('data',x=>logs+=x); server.stderr.on('data',x=>logs+=x);
try {
  const client = new AgntiaClient({baseUrl:`http://127.0.0.1:${port}`,token});
  let ready=false;
  for(let n=0;n<100;n++){try{await client.parentReadiness();ready=true;break;}catch{await new Promise(r=>setTimeout(r,100));}}
  assert(ready,'offline executor not ready');
  const rate=16000,count=rate*2, wav=Buffer.alloc(44+count*2);
  wav.write('RIFF',0);wav.writeUInt32LE(wav.length-8,4);wav.write('WAVEfmt ',8);
  wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
  wav.writeUInt32LE(rate,24);wav.writeUInt32LE(rate*2,28);wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);
  wav.write('data',36);wav.writeUInt32LE(count*2,40);
  for(let i=0;i<count;i++)wav.writeInt16LE(Math.round(1000*Math.sin(i*2*Math.PI*220/rate)),44+i*2);
  const p=await client.createProject('synthetic authorized fixture');
  const a=await client.upload(p.id,new Blob([wav]),'fixture.wav');
  const current=await client.getProject(p.id);
  const edited=await client.updateProject(p.id,{revision:current.revision,settings:{subtitles:'off',voice_enhancement:'off'},plan:{segments:[{asset_id:a.id,start:0,end:1}],clips:[]}});
  const operationId='a'.repeat(32);
  await assert.rejects(client.render(p.id,'preview'),e=>e instanceof AgntiaError && e.status===400);
  await assert.rejects(client.render(p.id,'preview',{revision:current.revision,operationId}),e=>e instanceof AgntiaError && e.status===409);
  const accepted=await client.render(p.id,'preview',{revision:edited.revision,operationId});
  assert.equal(accepted.id,operationId);assert.equal(accepted.revision,edited.revision);
  const done=await client.waitForJob(p.id,accepted.id,{timeoutMs:60000});
  assert.equal(done.outputs.length,1);
  const replay=await client.render(p.id,'preview',{revision:edited.revision,operationId});
  assert.equal(replay.id,accepted.id);assert.equal(replay.status,'done');
  const response=await client.download(done.outputs[0].url);
  const bytes=Buffer.from(await response.arrayBuffer());
  assert(bytes.length>100);assert.equal(bytes.subarray(4,8).toString(),'ftyp');
  const artifact={sha256:createHash('sha256').update(bytes).digest('hex'),bytes:bytes.length,revision:edited.revision,status:done.status,operationId};
  await writeFile(process.env.VIDEO_RECEIPT_PATH || 'governed-receipt.json',JSON.stringify(artifact,null,2));
  console.log('PASS governed offline preview and replay',JSON.stringify(artifact));
} catch(e){console.error(logs);throw e;}
finally{
  const exited=new Promise(resolve=>server.once('exit',resolve));server.kill('SIGTERM');
  await Promise.race([exited,new Promise(resolve=>setTimeout(()=>{if(server.exitCode===null)server.kill('SIGKILL');resolve();},5000))]);
  await rm(root,{recursive:true,force:true});
}
