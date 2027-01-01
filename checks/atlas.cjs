// Adapted from KNOMI Familiars 1.1 render.cjs. Run with the original sharp dependencies.
// Keep effect pixels on a separate layer, so composition uses the master artwork.
const fs=require('fs'),path=require('path')
const {createRequire}=require('module')
const sharp=createRequire(path.resolve(process.argv[2]||'artwork/knomi-1.1/package.json'))('sharp')
const root='assets/familiars',cast=Object.values(JSON.parse(fs.readFileSync(root+'/defaults.json')))
const accents=[[255,88,39],[255,181,34],[214,125,255],[255,56,219]]
accents.push([37,220,255])
async function build(){
 const record=JSON.parse(fs.readFileSync('artwork/knomi-1.1/provenance.json'))
 const hash = require('crypto').createHash
 for (const [file,digest] of Object.entries(record)) {
   if (file.endsWith('.gif') || file==='atlas.png' || file==='render.cjs') {
     const raw=fs.readFileSync('artwork/knomi-1.1/'+file)
     if (hash('sha256').update(raw).digest('hex')!==digest)throw Error('Baseline mismatch '+file)
   }
 }

for (const [a,theme] of cast.entries()){
 const path=root+'/'+theme
 const {states}=JSON.parse(fs.readFileSync(path+'/pack.json'))
 const cues=[],fx=[],poses=[]
 for(let p=0;p<4;p++){
  let art
  if(a<4){
   art=await sharp('artwork/knomi-1.1/atlas.png').extract({left:384*p,top:256*a,width:384,height:256}).ensureAlpha().raw().toBuffer()
   for(let t=0;t<art.length;t+=4){
    // The original separate poses have a matte-black background.
    art[t+3]=Math.min(255,Math.max(art[t],art[t+1],art[t+2])*14)
   }
  }else{
   art=await sharp('artwork/aether-master.png').extract({left:p%2*768,top:(p>>1)*512,width:768,height:512}).resize(384,256).ensureAlpha().raw().toBuffer()
  }
  const sprite=await sharp(art,{raw:{width:384,height:256,channels:4}}).trim({threshold:4}).png().toBuffer()
  poses.push(sprite)
 }
 for(let k=0;k<states.length;k++){
 const row=[]
 for(let i=0;i<8;i++){
 const t=i*Math.PI/4, s=Math.sin(t), c=Math.cos(t)
 const pose=[i==6?1:0,0,i==4?1:0,0,i<2?0:2,2,i==7?0:2,1,3,1,i%4<2?0:2,1][k]
 const x=5+Math.round(k==1?5*s:k==10?3*(i%2?1:-1):0)
 const y=5+Math.round(k==8?5*Math.cos(2*t):k==2?4*s:k==7||k==9?3:2*s)
 const frame=Buffer.alloc(164*112*4)
 const color=k==10?[255,50,60]:k==11?[119,200,255]:accents[a]
 function dot(u,v,r=1,col=color){
 u=Math.round(u);v=Math.round(v)
 for(let b=-r;b<=r;b++)for(let h=-r;h<=r;h++)if(b*b+h*h<=r*r&&u+h>=0&&u+h<164&&v+b>=0&&v+b<112)frame.set([...col,255],4*((v+b)*164+u+h))
 }
 function star(u,v,r){for(let j=-r;j<=r;j++){dot(u+j,v,0);dot(u,v+j,0)}dot(u,v,1,[255,249,202])}
 if(k===0||k===8||k===6){
 for(let j=0;j<(k===8?8:4);j++){
 const q=t+Math.PI*j/4, u=82+(j%2?1:-1)*(65+8*Math.cos(q)),v=13+((j*23+i*(k===8?7:3))%86)
 if(a===1){dot(u,v,3);dot(u-1,v,1,[255,250,177])}
 else if(a===2){dot(u-2,v-1,2);dot(u+2,v-1,2);dot(u,v+1,1,[255,247,255])}
 else if(a===0){dot(u,v,2);dot(u+1,v-2,1,[255,188,41])}
 else star(u,v,2+Math.round(1+c))
 }
 }
 if(k===1||k===2){for(let j=0;j<104;j+=3)dot(k===1?82+58*s:30+j,k===1?j+4:54+43*s,1)}
 if(k===3)for(let j=0;j<4;j++)star(12+139*(j%2),17+77*(j>>1),j==i>>1?6:2)
 if(k===4||k===5)for(let j=0;j<8;j++){
 if(k===4)dot(82+(j%2?1:-1)*(69+5*Math.sin(t+j)),100-(j*17+i*12)%96,2,[255,137,44])
 else for(let u=0;u<7;u++)dot(44+j*10+u,106+2*Math.sin(t+j),1,[255,147,50])
 }
 if(k===7)for(let z of [12,19])for(let j=0;j<12;j++)dot(z,18+j+2*s,2)
 if(k===9)dot(142,36+7*i,2,[101,177,255])
 if(k===10)for(let z of [12,151]){for(let j=0;j<15;j++)dot(z,35+j,2);dot(z,57,2)}
 if(k===11)for(let j=0;j<=i%4;j++)dot(8+j*5,31-j*4,2)
 row.push([pose,x,y])
 fx.push({input:frame,raw:{width:164,height:112,channels:4},left:i*164,top:k*112})
 }
 cues.push(row)
 }
 await sharp({create:{width:164*8,height:112*12,channels:4,background:'#00000000'}}).composite(fx).png().toFile(path+'/effects.png')
 for(let j=0;j<4;j++)fs.writeFileSync(path+'/pose'+j+'.png',poses[j])
 fs.writeFileSync(path+'/motion.json',JSON.stringify(cues))
 console.log(theme,cues.length,'loops')
}}
build().catch(e=>{console.error(e);process.exitCode=1})
