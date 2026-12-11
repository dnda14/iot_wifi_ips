package com.example.scanwifi
import com.example.scanwifi.network.ApiClient
import com.example.scanwifi.perception.WifiCapture
import com.example.scanwifi.application.Floor
import com.example.scanwifi.security.TokenSession
import android.Manifest
import android.app.Activity
import android.content.*
import android.content.pm.PackageManager
import android.net.wifi.WifiManager
import android.os.*
import android.graphics.*
import android.view.View
import android.widget.*
import org.json.*
import java.net.URL
import javax.net.ssl.HttpsURLConnection
import java.util.concurrent.Executors

class MainActivity: Activity() {
 private lateinit var wifi: WifiManager
 private lateinit var status: TextView
 private lateinit var url: EditText
 private lateinit var key: EditText
 private lateinit var participant: EditText
 private lateinit var map: Floor
 private val io=Executors.newSingleThreadExecutor()
 private val session=TokenSession(); private var endpoint=""; private var pending=false

 private val receiver=object:BroadcastReceiver(){override fun onReceive(c:Context,i:Intent){if(pending && i.getBooleanExtra(WifiManager.EXTRA_RESULTS_UPDATED,false)){pending=false;send()}}}
 override fun onCreate(b:Bundle?){super.onCreate(b);wifi=applicationContext.getSystemService(WIFI_SERVICE) as WifiManager
 val prefs=getSharedPreferences("settings",0);val layout=LinearLayout(this).apply{orientation=1;setPadding(20,20,20,20)}
 url=EditText(this).apply{hint="https://servidor:8443";setText(prefs.getString("url",""))};key=EditText(this).apply{hint="Clave de acceso";inputType=129};participant=EditText(this).apply{hint="ID participante (opcional)";setText(prefs.getString("participant",""))};status=TextView(this);map=Floor(this);val button=Button(this).apply{text="Conectar y localizar";setOnClickListener{start()}}
 layout.addView(url);layout.addView(key);layout.addView(participant);layout.addView(button);layout.addView(status);layout.addView(map,LinearLayout.LayoutParams(-1,0,1f));setContentView(layout)
 if(Build.VERSION.SDK_INT>=33)registerReceiver(receiver,IntentFilter(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION),Context.RECEIVER_NOT_EXPORTED) else registerReceiver(receiver,IntentFilter(WifiManager.SCAN_RESULTS_AVAILABLE_ACTION))
 if(url.text.isNotBlank())status.text="Introduce la clave para iniciar el escaneo seguro."
 }
 private fun start(){if(checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)!=PackageManager.PERMISSION_GRANTED){requestPermissions(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION,Manifest.permission.ACCESS_COARSE_LOCATION),1);return};if(!wifi.isWifiEnabled){status.text="Activa WiFi";return};endpoint=url.text.toString().trimEnd('/');if(!endpoint.startsWith("https://")){status.text="Se requiere HTTPS";return};getSharedPreferences("settings",0).edit().putString("url",endpoint).putString("participant",participant.text.toString()).apply();pending=true;status.text="Escaneando…";if(!wifi.startScan()){pending=false;status.text="Escaneo limitado. Intenta más tarde."};Handler(Looper.getMainLooper()).postDelayed({if(pending){pending=false;status.text="No llegó un escaneo nuevo. Reintenta."}},15000)}
 override fun onRequestPermissionsResult(r:Int,p:Array<String>,g:IntArray){super.onRequestPermissionsResult(r,p,g);if(r==1&&checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)==PackageManager.PERMISSION_GRANTED)start()}
 private fun send(){val readings=WifiCapture.readings(wifi);val secret=key.text.toString();val who=participant.text.toString().trim().lowercase();val base=endpoint;io.execute{try{val meta=JSONObject().put("brand",Build.MANUFACTURER).put("model",Build.MODEL).put("android",Build.VERSION.RELEASE.toIntOrNull()?:0);session.token=ApiClient.post(base,"/token",JSONObject().put("key",secret).put("device",meta).put("participant",who)).getString("token");val result=ApiClient.post(base,"/locate",JSONObject().put("scans",JSONArray().put(readings)),session.token);runOnUiThread{if(result.optString("status")=="ok"){map.point=result.getString("point");val src=result.getJSONArray("sources");status.text="Ubicación: ${map.point}\nConfianza heurística: ${result.getInt("confidence")}%\nDispositivo de referencia: "+(0 until src.length()).joinToString{src.getJSONObject(it).getString("model")}}else{map.point="";status.text="Sin ubicación: ${result.optString("status")}"};map.invalidate()}}catch(e:Exception){runOnUiThread{status.text="Error: ${e.message}";map.point="";map.invalidate()}}}}
 override fun onDestroy(){unregisterReceiver(receiver);io.shutdownNow();super.onDestroy()}
}
