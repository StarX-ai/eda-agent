/* Reuse official protocol upgrade functions verbatim; no geometry conversion here. */
const fs = require('fs'), vm = require('vm'), path = require('path');
const spec = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const acorn = require(spec.acorn);
const source = fs.readFileSync(spec.ui, 'utf8');
const body = acorn.parse(source, {ecmaVersion:'latest'}).body[0].expression.callee.body.body;
const names=[], functions=[], initializers={};
for (const node of body) {
  if (node.type==='FunctionDeclaration') functions.push(source.slice(node.start,node.end));
  if (node.type!=='VariableDeclaration') continue;
  for (const d of node.declarations) {
    if (d.id.type!=='Identifier') continue;
    names.push(d.id.name);
    if (['z','w4','GA'].includes(d.id.name)) initializers[d.id.name]=source.slice(d.start,d.end);
  }
}
if (!['z','w4','GA'].every(n=>initializers[n])) throw Error('Pinned UI module layout changed');
const code='var '+names.join(',')+';\n'+functions.join('\n')+'\n'+
  ['z','w4','GA'].map(n=>initializers[n]+';').join('\n')+
  '\nGA();globalThis.upgradeSymbol=kga;globalThis.upgradeFootprint=Iga;';
const context={console,require,crypto:require('crypto').webcrypto,TextEncoder,TextDecoder,setTimeout,clearTimeout,Buffer};
vm.createContext(context);vm.runInContext(code,context,{timeout:30000});
const libraries={symbols:{},footprints:{},devices:{}};
for (const [kind,key,type] of [['symbol','symbols','SYMBOL'],['footprint','footprints','FOOTPRINT']]) {
  const r=JSON.parse(fs.readFileSync(spec.sources[kind],'utf8')).result;
  let canvas=r.dataStr;
  if (!canvas.startsWith('{"type":"DOCHEAD"')) canvas=kind==='symbol'
    ? context.upgradeSymbol(r.uuid,canvas).dataStr : context.upgradeFootprint(r.uuid,canvas,false);
  if (!canvas || !canvas.includes('"docType":"'+type+'"')) throw Error('Invalid upgraded '+kind);
  libraries[key][r.uuid]={...r,title:r.display_title||r.title,canvas};
  fs.writeFileSync(path.join(spec.savingDirPath,kind+'-upgraded.txt'),canvas,'utf8');
}
// Device title differs from library display_title; source JSON remains unchanged.
const item=spec.item;
libraries.devices[item.uuid]={...item,attributes:{...item.attributes,...(item.description?{Description:item.description}:{})}};
const params={decodingOptions:{decodingType:'easyeda-pro-2',
  decodingData:[{fileName:'libraries.json',source:JSON.stringify(libraries)}],decoderOptions:{librariesPlacing:true}},
  encodingOptions:{encodingType:'altium',encoderOptions:{},savingDirPath:spec.savingDirPath,savingFileName:spec.fileName},
  projectName:spec.projectName};
fs.writeFileSync(spec.paramsPath,JSON.stringify(params),'utf8');
console.log('Prepared official conversion input:',spec.paramsPath);
