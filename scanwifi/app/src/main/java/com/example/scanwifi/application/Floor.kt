package com.example.scanwifi.application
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

 class Floor(context:Context):View(context){var point="";private val p=Paint(3);override fun onDraw(c:Canvas){super.onDraw(c);val w=width/6f;val h=height/5f;for(l in 0..1){p.color=Color.DKGRAY;p.textSize=30f;c.drawText("Lab ${l+3}",l*3*w+8,30f,p);for(i in 0..11){val n=(i/3)*3+3-i%3;val x=(l*3+i%3)*w;val y=40+(i/3)*h+(if(i>=9) h*.25f else 0f);val id="LAB${l+3}_P${n.toString().padStart(2,'0')}";p.color=if(id==point)Color.rgb(80,180,120) else Color.rgb(225,230,240);c.drawRect(x+3,y+3,x+w-3,y+h-3,p);p.color=Color.BLACK;p.textSize=25f;c.drawText("P$n",x+8,y+32,p);val router=mapOf("LAB3_P09" to 1,"LAB3_P05" to 2,"LAB3_P03" to 3,"LAB3_P04" to 4,"LAB4_P09" to 5,"LAB4_P05" to 6,"LAB4_P04" to 7)[id];if(router!=null){p.color=Color.RED;c.drawText("S$router",x+8,y+60,p)}}}}}

