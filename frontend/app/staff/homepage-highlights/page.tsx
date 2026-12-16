"use client";
import {useEffect,useState} from "react";
import { token } from "@/src/lib/staff-auth";
const API=process.env.NEXT_PUBLIC_API_URL??"https://myhbpl.org";
function Editor({kind}:{kind:"toppers"|"videos"}) {
 const [items,setItems]=useState<any[]>([]),[editing,setEditing]=useState<any>(null),[error,setError]=useState(""),[busy,setBusy]=useState(false),[preview,setPreview]=useState("");
 const base=API+"/api/admin/homepage-"+kind+"/";
 async function load(){const r=await fetch(base,{headers:{Authorization:"Token "+token()},cache:"no-store"});if(!r.ok)throw Error("Could not load entries.");setItems(await r.json());}
 useEffect(()=>{load().catch(e=>setError(e.message));},[]);
 useEffect(()=>()=>{if(preview)URL.revokeObjectURL(preview);},[preview]);
 async function request(url:string,method:string,body:FormData| string){
 setBusy(true);setError("");
 try{const r=await fetch(url,{method,headers:{Authorization:"Token "+token(),...(typeof body==="string"?{"Content-Type":"application/json"}:{})},body});const d=await r.json();if(!r.ok)throw Error(Object.entries(d).map(([k,v])=>k+": "+String(v)).join(" ? "));await load();return true;}catch(e){setError(e instanceof Error?e.message:"Request failed.");return false;}finally{setBusy(false);}
 }
 return <section className="bg-white p-6 rounded-2xl space-y-5 border border-border">
 <div className="flex justify-between"><h2 className="text-xl font-bold text-primary">{kind==="toppers"?"Toppers":"YouTube Videos"}</h2><button onClick={()=>{setEditing({});setPreview("");setError("");}}>Add {kind==="toppers"?"topper":"video"}</button></div>
 {error&&<p role="alert" className="text-red-700">{error}</p>}
 {editing&&<form key={editing.id??"new"} className="grid gap-4" onSubmit={async e=>{e.preventDefault();const body=new FormData(e.currentTarget);if(kind==="toppers")body.set("photo_permission_confirmed",body.has("photo_permission_confirmed")?"true":"false");const photo=body.get("photo");if(photo instanceof File&&!photo.size)body.delete("photo");if(await request(base+(editing.id?editing.id+"/":""),editing.id?"PATCH":"POST",body)){setEditing(null);setPreview("");}}}>
 {(kind==="toppers"?[["competition_year","Competition year",2026],["rank","Rank (1–10; ties allowed)",1],["student_name","Student name",""],["class_name","Class",""],["school_name","School",""]]:[["year","Year",2026],["title","Video title",""],["youtube_url","YouTube link",editing.watch_url??""],["display_order","Display order",0]]).map(([key,label,fallback])=><label key={String(key)} className="grid gap-1 text-sm font-semibold">{label}<input className="border rounded-lg p-3 w-full" name={String(key)} required defaultValue={editing[String(key)]??fallback} type={typeof fallback==="number"?"number":"text"} min={key==="rank"?1:0} max={key==="rank"?10:undefined}/></label>)}
 {kind==="toppers"?<><label>Photo (JPEG, PNG or WebP; up to 5 MB)<input name="photo" type="file" accept="image/jpeg,image/png,image/webp" onChange={e=>setPreview(e.target.files?.[0]?URL.createObjectURL(e.target.files[0]):"")}/></label>{(preview||editing.photo_url)&&<img className="w-32 h-40 object-cover rounded-lg" src={preview||editing.photo_url} alt="Photo preview"/>}<label className="flex gap-3"><input name="photo_permission_confirmed" type="checkbox" defaultChecked={editing.photo_permission_confirmed}/>I confirm HBPL has permission to publish this student's photo and details.</label></>:editing.embed_url&&<iframe className="aspect-video w-full max-w-lg" title="Video preview" src={editing.embed_url+"?autoplay=0"} allowFullScreen/>}
 <p className="text-sm text-text-body">Save as a draft, review, then publish. Video previews are available after saving.</p><div className="flex gap-4"><button disabled={busy} className="bg-primary text-white px-5 py-2 rounded-lg">Save</button><button type="button" disabled={busy} onClick={()=>setEditing(null)}>Cancel</button></div></form>}
 {items.length===0&&<p>No entries yet.</p>}
 {items.map(item=><div key={item.id} className="border-t py-4 flex flex-wrap items-center gap-4"><span className="flex-1 font-semibold">{kind==="toppers"?item.rank+". "+item.student_name:item.display_order+". "+item.title} <small className="font-normal">({item.status})</small></span><button disabled={busy} onClick={()=>{setEditing(item);setPreview("");}}>Edit / Preview</button><button disabled={busy} onClick={()=>request(base+item.id+"/status/","POST",JSON.stringify({action:item.status==="published"?"unpublish":"publish"}))}>{item.status==="published"?"Unpublish":"Publish"}</button>{item.status!=="archived"&&<button disabled={busy} className="text-red-700" onClick={()=>{if(confirm("Remove this entry from the homepage?"))request(base+item.id+"/status/","POST",JSON.stringify({action:"archive"}));}}>Remove</button>}</div>)}
 </section>;
}
export default function Page(){return <div className="max-w-5xl mx-auto space-y-6"><h1 className="text-3xl font-bold text-primary">Homepage Highlights</h1><p>Manage the 2026 toppers and event videos. New entries remain hidden until published.</p><Editor kind="toppers"/><Editor kind="videos"/></div>;}
