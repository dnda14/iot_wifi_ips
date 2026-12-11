package com.example.scanwifi.perception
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

object WifiCapture {
 val routers=setOf("30:b5:c2:ef:3e:f0","a4:88:73:40:a4:00","fc:5a:1d:7e:0e:48","02:17:c8:5f:b0:43","98:97:d1:93:e6:52","a4:88:73:40:b7:a0","70:0b:01:ef:f6:26")
 fun readings(wifi:WifiManager):JSONArray { val readings=JSONArray();val now=SystemClock.elapsedRealtimeNanos()/1000;for(s in wifi.scanResults){val age=(now-s.timestamp)/1000000.0;if(s.BSSID.lowercase() in routers && age in 0.0..5.0 && s.level in -110..-1)readings.put(JSONObject().put("bssid",s.BSSID).put("rssi",s.level).put("age",age))};return readings }
}
