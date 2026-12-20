"use strict";
const output=document.querySelector('#voiceState'), end=document.querySelector('#stopVoice');
let active;
function stop(message='Stoppet'){
  if(active){active.abort.abort();active.pc.close();active.ctx.close();clearInterval(active.poll);active.card.style.outline='';active=null}
  output.textContent=message;end.disabled=true;
}
end.onclick=()=>stop();
window.addEventListener('pagehide',()=>stop());
async function play(queue){
  stop();
  if(!queue.length)return stop('Ferdig.');
  let [card,...rest]=queue;
  const pc=new RTCPeerConnection(),ctx=new AudioContext(),abort=new AbortController();
  const item=active={pc,ctx,abort,card};
  end.disabled=false;
  card.style.outline='2px solid #31a090';
  output.textContent='Kobler til · '+card.querySelector('b').textContent;
  const limit=performance.now()+55000;
  let last=0,started=0,analyser;
  const pcm=new Float32Array(1024);
  item.poll=setInterval(()=>{
    const now=performance.now();
    if(active!==item)return;
    if(analyser){
      analyser.getFloatTimeDomainData(pcm);
      if(pcm.some(x=>Math.abs(x)>.013))last=now;
    }
    if(last && now-last>2700)play(rest);
    else if(now>limit || (!last && started && now-started>14000))stop('Stoppet ved tidsgrensen. Prøv ett innlegg.');
  },120);
  try{
    await ctx.resume();
    if(active!==item)return;
    const source=ctx.createConstantSource();source.offset.value=0;
    const dest=ctx.createMediaStreamDestination();source.connect(dest);source.start();
    pc.addTrack(dest.stream.getAudioTracks()[0],dest.stream);
    pc.ontrack=e=>{
      if(active!==item)return;
      analyser=ctx.createAnalyser();analyser.fftSize=1024;
      ctx.createMediaStreamSource(new MediaStream([e.track])).connect(analyser).connect(ctx.destination);
    };
    const channel=pc.createDataChannel('oai-events');
    channel.onmessage=e=>{
      if(active!==item)return;
      const event=JSON.parse(e.data);
      if(event.type==='session.started'){started=performance.now();output.textContent='Snakker · '+card.querySelector('b').textContent}
      if(event.type==='error')stop('OpenAI avbrøt talen.');
    };
    await pc.setLocalDescription(await pc.createOffer());
    if(pc.iceGatheringState!=='complete')await new Promise(resolve=>{
      pc.onicegatheringstatechange=()=>{if(pc.iceGatheringState==='complete')resolve()};
      setTimeout(resolve,3000)
    });
    if(active!==item)return;
    const res=await fetch('/voice',{method:'POST',signal:abort.signal,headers:{'Content-Type':'application/json','X-CSRF':end.dataset.token},body:JSON.stringify({id:Number(card.dataset.speaker),sdp:pc.localDescription.sdp})});
    if(!res.ok)throw Error();
    await pc.setRemoteDescription({type:'answer',sdp:(await res.json()).sdp});
  }catch{if(active===item)stop('Tale utilgjengelig. Sjekk innlogging, Live API-tilgang og nettverk.')}
}
for(const button of document.querySelectorAll('.speak')){
  button.onclick=()=>{
    const card=button.closest('[data-speaker]');
    const list=card?[card]:[...button.closest('details').querySelectorAll('[data-speaker]')];
    if(confirm('Spill av '+list.length+' AI-innlegg med betalt OpenAI Live? Teksten sendes til OpenAI, én økt per innlegg.'))play(list)
  }
}
