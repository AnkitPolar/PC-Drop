package com.ankitpolar.pcdrop

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import android.provider.OpenableColumns
import fi.iki.elonen.NanoHTTPD
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.URLDecoder
import java.util.concurrent.CopyOnWriteArrayList

data class SharedFile(val id: String, val uri: Uri, val name: String, val size: Long)

class LocalServer(
    private val context: Context,
    port: Int,
    private val onLog: (String) -> Unit
) : NanoHTTPD(port) {

    val sharedFiles = CopyOnWriteArrayList<SharedFile>()

    fun setFiles(uris: List<Uri>) {
        sharedFiles.clear()
        uris.forEachIndexed { idx, uri ->
            var name = "file_$idx"
            var size = 0L
            context.contentResolver.query(uri, null, null, null, null)?.use { c ->
                val nameIdx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                val sizeIdx = c.getColumnIndex(OpenableColumns.SIZE)
                if (c.moveToFirst()) {
                    if (nameIdx >= 0) name = c.getString(nameIdx) ?: name
                    if (sizeIdx >= 0) size = c.getLong(sizeIdx)
                }
            }
            sharedFiles.add(SharedFile(idx.toString(), uri, name, size))
        }
    }

    override fun serve(session: IHTTPSession): Response {
        val uri = session.uri
        return try {
            when {
                uri == "/" && session.method == Method.GET ->
                    newFixedLengthResponse(Response.Status.OK, "text/html; charset=utf-8", WEB_HTML)

                uri == "/api/files" && session.method == Method.GET -> {
                    val arr = JSONArray()
                    for (f in sharedFiles) {
                        arr.put(JSONObject().apply {
                            put("id", f.id)
                            put("name", f.name)
                            put("size", f.size)
                        })
                    }
                    newFixedLengthResponse(Response.Status.OK, "application/json", arr.toString())
                }

                uri == "/download" && session.method == Method.GET -> {
                    val id = session.parameters["id"]?.firstOrNull() ?: ""
                    val sf = sharedFiles.find { it.id == id }
                        ?: return newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "Not found")
                    val stream = context.contentResolver.openInputStream(sf.uri)
                        ?: return newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "Unreadable")
                    val res = if (sf.size > 0) {
                        newFixedLengthResponse(Response.Status.OK, "application/octet-stream", stream, sf.size)
                    } else {
                        newChunkedResponse(Response.Status.OK, "application/octet-stream", stream)
                    }
                    val safe = sf.name.replace("\"", "")
                    res.addHeader("Content-Disposition", "attachment; filename=\"$safe\"")
                    onLog("Sent: ${sf.name}")
                    res
                }

                uri == "/upload" && session.method == Method.POST -> {
                    val rawName = session.parameters["name"]?.firstOrNull() ?: "received.bin"
                    val fileName = File(URLDecoder.decode(rawName, "UTF-8")).name.ifBlank { "received.bin" }
                    val contentLength = session.headers["content-length"]?.toLongOrNull() ?: 0L
                    saveIncomingStream(fileName, session.inputStream, contentLength)
                    onLog("Saved to Downloads/PC Drop: $fileName")
                    newFixedLengthResponse(Response.Status.OK, MIME_PLAINTEXT, "OK")
                }

                else -> newFixedLengthResponse(Response.Status.NOT_FOUND, MIME_PLAINTEXT, "Not found")
            }
        } catch (e: Exception) {
            onLog("Error: ${e.message}")
            newFixedLengthResponse(Response.Status.INTERNAL_ERROR, MIME_PLAINTEXT, e.message ?: "Error")
        }
    }

    private fun saveIncomingStream(fileName: String, input: java.io.InputStream, length: Long) {
        val out = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val values = ContentValues().apply {
                put(MediaStore.Downloads.DISPLAY_NAME, fileName)
                put(MediaStore.Downloads.MIME_TYPE, "application/octet-stream")
                put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/PC Drop")
            }
            val itemUri = context.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IllegalStateException("Could not create download entry")
            context.contentResolver.openOutputStream(itemUri)
                ?: throw IllegalStateException("Could not open output stream")
        } else {
            val dir = File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "PC Drop")
            dir.mkdirs()
            FileOutputStream(File(dir, fileName))
        }

        out.use { os ->
            val buf = ByteArray(131072)
            var remaining = length
            while (remaining > 0) {
                val read = input.read(buf, 0, minOf(buf.size.toLong(), remaining).toInt())
                if (read <= 0) break
                os.write(buf, 0, read)
                remaining -= read
            }
            os.flush()
        }
    }

    companion object {
        private const val WEB_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><title>PC Drop Mobile</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:#09090b;color:#f4f4f5;padding:16px;display:flex;justify-content:center}
.card{background:#121216;border:1px solid #26262e;border-radius:20px;padding:20px;width:100%;max-width:480px}
h1{font-size:1.35rem;text-align:center;margin-bottom:4px}
p{color:#a1a1aa;font-size:.82rem;text-align:center;margin-bottom:16px}
.box{background:#09090b;border:1px dashed #2e2e38;border-radius:14px;padding:22px;text-align:center;cursor:pointer;margin-bottom:14px}
.btn{width:100%;padding:13px;border:none;border-radius:12px;background:#6366f1;color:#fff;font-weight:600;font-size:.95rem;cursor:pointer}
.btn:disabled{opacity:.45}
.sec{font-size:.75rem;text-transform:uppercase;color:#a1a1aa;font-weight:700;margin:18px 0 8px}
.item{background:#1a1a20;border:1px solid #26262e;border-radius:12px;padding:10px 12px;display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:10px}
.name{font-size:.86rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
.dl{background:#10b981;color:#fff;text-decoration:none;padding:6px 12px;border-radius:9px;font-size:.78rem;font-weight:600}
.bar{height:6px;background:#1a1a20;border-radius:99px;overflow:hidden;margin-top:10px;display:none}
.fill{height:100%;width:0%;background:#38bdf8}
.st{text-align:center;font-size:.8rem;color:#38bdf8;margin-top:8px}
</style></head><body><div class="card">
<h1>PC Drop</h1><p>Direct Phone ↔ Phone Transfer (No PC)</p>
<div class="box" onclick="document.getElementById('fi').click()">
<b>Tap to send files to this phone</b><br><small style="color:#a1a1aa">Works on iPhone, iPad &amp; Android</small>
<input id="fi" type="file" multiple hidden>
</div>
<button class="btn" id="sb" disabled onclick="sendAll()">Select Files to Send</button>
<div class="bar" id="bar"><div class="fill" id="fill"></div></div>
<div class="st" id="st"></div>
<div class="sec">Files Shared By Host Phone</div>
<div id="list"><p style="margin:8px 0">Loading...</p></div>
</div><script>
let picked=[];const fi=document.getElementById('fi'),sb=document.getElementById('sb');
fi.onchange=()=>{picked=Array.from(fi.files);sb.disabled=!picked.length;sb.textContent=picked.length?('Send '+picked.length+' File(s)'):'Select Files to Send';};
async function sendAll(){
  sb.disabled=true;document.getElementById('bar').style.display='block';
  for(let i=0;i<picked.length;i++){
    const f=picked[i];document.getElementById('st').textContent='Sending '+f.name+' ('+(i+1)+'/'+picked.length+')...';
    await new Promise((res,rej)=>{
      const x=new XMLHttpRequest();x.open('POST','/upload?name='+encodeURIComponent(f.name),true);
      x.setRequestHeader('Content-Type','application/octet-stream');
      x.upload.onprogress=e=>{if(e.lengthComputable)document.getElementById('fill').style.width=((e.loaded/e.total)*100).toFixed(1)+'%';};
      x.onload=()=>x.status===200?res():rej();x.onerror=rej;x.send(f);
    });
  }
  document.getElementById('fill').style.width='100%';
  document.getElementById('st').textContent='Sent '+picked.length+' file(s) successfully!';
  picked=[];fi.value='';sb.textContent='Select More Files';sb.disabled=false;
}
async function loadShared(){
  try{
    const r=await fetch('/api/files',{cache:'no-store'});const arr=await r.json();
    const el=document.getElementById('list');
    if(!arr.length){el.innerHTML='<p style="margin:6px 0">No files selected on host phone yet.</p>';return;}
    el.innerHTML=arr.map(function(f){return '<div class="item"><span class="name">'+f.name.replace(/</g,'&lt;')+'</span><a class="dl" href="/download?id='+encodeURIComponent(f.id)+'" download>Save</a></div>';}).join('');
  }catch(e){}
}
loadShared();setInterval(loadShared,3000);
</script></body></html>"""
    }
}