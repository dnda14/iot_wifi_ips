package com.example.scanwifi.network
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

object ApiClient {
 fun post(base:String,path:String,data:JSONObject,auth:String=""):JSONObject{val c=URL(base+path).openConnection() as HttpsURLConnection;try{c.requestMethod="POST";c.connectTimeout=10000;c.readTimeout=10000;c.doOutput=true;c.setRequestProperty("Content-Type","application/json");if(auth.isNotEmpty())c.setRequestProperty("Authorization","Bearer $auth");c.outputStream.use{it.write(data.toString().toByteArray())};if(c.responseCode !in 200..299)throw Exception("HTTP ${c.responseCode}");return JSONObject(c.inputStream.bufferedReader().use{it.readText()})}finally{c.disconnect()}}
}
