"use client";
import {useCallback,useEffect,useRef,useState} from "react";
import { token } from "@/src/lib/staff-auth";
const API=process.env.NEXT_PUBLIC_API_URL??"https://myhbpl.org";
const categories=["Action","Ceremony","Team","Other"];
type Photo={id:number;title:string;category:string;event:number|null;event_title?:string;image_url:string;thumbnail_url:string;is_published:boolean};
type Upload={key:string;file:File;url:string;caption:string;status:"ready"|"uploading"|"saved"|"failed";error:string};
const field="w-full border border-slate-300 rounded-xl px-3 py-2.5 bg-white text-sm";
const button="rounded-xl px-4 py-2.5 bg-primary text-white text-sm font-semibold disabled:opacity-50";
async function api(path:string,options:RequestInit={}){
 const response=await fetch(API+"/api/"+path,{...options,headers:{Authorization:"Token "+token(),...options.headers},cache:"no-store"});
 if(!response.ok){const body=await response.json().catch(()=>({detail:"Request failed."}));throw Error(Object.entries(body).map(([k,v])=>k+": "+String(v)).join(" "));}
 return response.status===204?null:response.json();
}
function PrivatePhoto({url,alt}:{url:string;alt:string}){
 const [src,setSrc]=useState("");
 useEffect(()=>{let active=true,objectUrl="";fetch(url,{headers:{Authorization:"Token "+token()},cache:"no-store"}).then(r=>{if(!r.ok)throw Error();return r.blob();}).then(blob=>{objectUrl=URL.createObjectURL(blob);if(active)setSrc(objectUrl);else URL.revokeObjectURL(objectUrl);}).catch(()=>{});return()=>{active=false;if(objectUrl)URL.revokeObjectURL(objectUrl);};},[url]);
 return src?<img src={src} alt={alt} className="w-full aspect-[4/3] object-cover"/>:<div className="aspect-[4/3] bg-slate-100"/>;
}
export default function GalleryPage(){
 const [photos,setPhotos]=useState<Photo[]>([]),[events,setEvents]=useState<{id:number;title:string}[]>([]);
 const [queue,setQueue]=useState<Upload[]>([]),[showUpload,setShowUpload]=useState(false);
 const [category,setCategory]=useState("Action"),[event,setEvent]=useState("");
 const [selected,setSelected]=useState<number[]>([]),[filter,setFilter]=useState("all");
 const [busy,setBusy]=useState(false),[error,setError]=useState(""),[loading,setLoading]=useState(true);
 const [editing,setEditing]=useState<Photo|null>(null),[replacement,setReplacement]=useState<File|null>(null);
 const urls=useRef<string[]>([]);
 useEffect(()=>()=>urls.current.forEach(URL.revokeObjectURL),[]);
 const load=useCallback(async()=>{try{const [p,e]=await Promise.all([api("admin/gallery/"),api("admin/gallery/events/")]);setPhotos(p);setEvents(e);}catch(e){setError(String(e));}finally{setLoading(false);}},[]);
 useEffect(()=>{void load();},[load]);
 function add(files:FileList|File[]){const next=Array.from(files).map(file=>{const url=URL.createObjectURL(file);urls.current.push(url);return {key:crypto.randomUUID(),file,url,caption:"",status:"ready" as const,error:""};});setQueue(q=>[...q,...next]);}
 function update(key:string,patch:Partial<Upload>){setQueue(q=>q.map(item=>item.key===key?{...item,...patch}:item));}
 async function upload(){
 setBusy(true);setError("");
 const pending=queue.filter(q=>q.status==="ready"||q.status==="failed");
 // Three concurrent files bound memory and request size; successful files are never retried.
 for(let i=0;i<pending.length;i+=3)await Promise.all(pending.slice(i,i+3).map(async item=>{
 update(item.key,{status:"uploading",error:""});
 const body=new FormData();body.append("upload_key",item.key);body.append("image",item.file);body.append("title",item.caption);body.append("category",category);if(event)body.append("event",event);
 try{await api("admin/gallery/",{method:"POST",body});update(item.key,{status:"saved"});}catch(e){update(item.key,{status:"failed",error:String(e)});}
 }));
 await load();setBusy(false);
 }
 async function publish(ids:number[],published:boolean){setBusy(true);setError("");try{await api("admin/gallery/publish/",{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({ids,published})});setSelected([]);await load();}catch(e){setError(String(e));}finally{setBusy(false);}}
 async function remove(photo:Photo){if(!confirm("Remove this photo?"))return;setBusy(true);try{await api("admin/gallery/"+photo.id+"/",{method:"DELETE"});setSelected(s=>s.filter(id=>id!==photo.id));await load();}catch(e){setError(String(e));}finally{setBusy(false);}}
 const visible=photos.filter(p=>filter==="all"||(filter==="draft"?!p.is_published:p.is_published));
 const done=queue.filter(q=>q.status==="saved"||q.status==="failed").length;
 return <div className="space-y-6 max-w-7xl mx-auto">
 <header className="flex flex-wrap justify-between items-center gap-4"><div><h1 className="text-3xl font-bold text-primary">Gallery</h1><p className="text-sm text-slate-600">{photos.length} photos ? Review drafts before publishing</p></div><div className="flex gap-3"><button className={button} onClick={()=>setShowUpload(true)}>Bulk Upload Photos</button><button className={button} onClick={()=>setShowUpload(true)}>Upload Image</button></div></header>
 {error&&<p role="alert" className="bg-red-50 text-red-700 p-4 rounded-xl">{error}</p>}
 {showUpload&&<section className="bg-white rounded-2xl border p-5 space-y-5"><h2 className="text-xl font-bold text-primary">Bulk Upload Photos</h2><div className="grid sm:grid-cols-2 gap-4"><label>Destination category<select disabled={busy||queue.some(q=>q.status==="saved")} className={field} value={category} onChange={e=>setCategory(e.target.value)}>{categories.map(c=><option key={c}>{c}</option>)}</select></label><label>Event (optional)<select disabled={busy||queue.some(q=>q.status==="saved")} className={field} value={event} onChange={e=>setEvent(e.target.value)}><option value="">No linked event</option>{events.map(e=><option key={e.id} value={e.id}>{e.title}</option>)}</select></label></div>
 <label className="block border-2 border-dashed rounded-xl p-8 text-center cursor-pointer" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!busy)add(e.dataTransfer.files);}}>Drop photos here or choose files<input disabled={busy} className="block mx-auto mt-3 max-w-full" type="file" multiple accept="image/jpeg,image/png,image/webp" onChange={e=>{if(e.target.files)add(e.target.files);e.target.value="";}}/><span className="block text-sm text-slate-500 mt-2">JPEG, PNG or WebP ? 10 MB per photo ? up to 25 megapixels</span></label>
 <div aria-live="polite">{queue.length} selected ? {queue.filter(q=>q.status==="saved").length} saved ? {queue.filter(q=>q.status==="failed").length} failed</div><progress className="w-full" max={queue.length||1} value={done}/>
 <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">{queue.map(item=><article key={item.key} className="border rounded-xl overflow-hidden"><img src={item.url} alt="" className="w-full aspect-video object-cover bg-slate-100"/><div className="p-3 space-y-2"><p className="text-sm break-all">{item.file.name}</p><input aria-label={"Caption for "+item.file.name} className={field} placeholder="Optional caption" maxLength={200} disabled={busy||item.status==="saved"} value={item.caption} onChange={e=>update(item.key,{caption:e.target.value})}/><p className="text-sm">{item.status}</p>{item.error&&<p className="text-sm text-red-700">{item.error}</p>}<button disabled={busy} className="text-sm underline" onClick={()=>{URL.revokeObjectURL(item.url);setQueue(q=>q.filter(f=>f.key!==item.key));}}>Remove from queue</button></div></article>)}</div>
 <div className="flex flex-wrap gap-3"><button disabled={busy||!queue.some(q=>q.status==="ready"||q.status==="failed")} className={button} onClick={upload}>{busy?"Uploading?":"Upload pending / retry failed"}</button><button disabled={busy} onClick={()=>{queue.forEach(q=>URL.revokeObjectURL(q.url));setQueue([]);setShowUpload(false);}}>Close / clear queue</button></div></section>}
 <div className="flex flex-wrap gap-4 items-center"><select aria-label="Publication filter" className={field+" max-w-48"} value={filter} onChange={e=>{setFilter(e.target.value);setSelected([]);}}><option value="all">All photos</option><option value="draft">Drafts</option><option value="published">Published</option></select><button disabled={busy||!selected.length} className={button} onClick={()=>publish(selected,true)}>Publish selected ({selected.length})</button><button disabled={busy||!selected.length} onClick={()=>publish(selected,false)}>Unpublish selected</button><label><input type="checkbox" checked={visible.length>0&&visible.every(p=>selected.includes(p.id))} onChange={e=>setSelected(e.target.checked?visible.map(p=>p.id):[])}/> Select visible</label></div>
 {loading?<p>Loading photos?</p>:!visible.length?<p>No photos in this view.</p>:<div className="grid sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">{visible.map(photo=><article key={photo.id} className="bg-white rounded-xl border overflow-hidden"><PrivatePhoto url={photo.thumbnail_url} alt={photo.title}/><div className="p-4 space-y-3"><label className="flex gap-2"><input type="checkbox" checked={selected.includes(photo.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,photo.id]:s.filter(id=>id!==photo.id))}/><span className="font-semibold break-words">{photo.title||"Untitled photo"}</span></label><p className="text-sm text-slate-600">{photo.category}{photo.event_title?" ? "+photo.event_title:""} ? {photo.is_published?"Published":"Draft"}</p><div className="flex flex-wrap gap-3 text-sm"><button disabled={busy} onClick={()=>{setEditing(photo);setReplacement(null);}}>Edit caption / photo</button><button disabled={busy} onClick={()=>publish([photo.id],!photo.is_published)}>{photo.is_published?"Unpublish":"Publish"}</button><button disabled={busy} className="text-red-700" onClick={()=>remove(photo)}>Remove</button></div></div></article>)}</div>}
 {editing&&<div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4"><form className="bg-white rounded-2xl p-6 w-full max-w-lg space-y-4" onSubmit={async e=>{e.preventDefault();setBusy(true);setError("");const body=new FormData();body.append("title",editing.title);body.append("category",editing.category);if(replacement)body.append("image",replacement);try{await api("admin/gallery/"+editing.id+"/",{method:"PATCH",body});setEditing(null);await load();}catch(e){setError(String(e));}finally{setBusy(false);}}}><h2 className="font-bold text-xl">Edit photo</h2><label>Caption<input className={field} maxLength={200} value={editing.title} onChange={e=>setEditing({...editing,title:e.target.value})}/></label><label className="block">Replace photo<input className="block max-w-full" type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setReplacement(e.target.files?.[0]??null)}/></label><p className="text-sm">Replacing a photo returns it to draft for review.</p>{error&&<p role="alert" className="text-red-700">{error}</p>}<div className="flex gap-4"><button disabled={busy} className={button}>Save</button><button disabled={busy} type="button" onClick={()=>setEditing(null)}>Cancel</button></div></form></div>}
 </div>;
}
