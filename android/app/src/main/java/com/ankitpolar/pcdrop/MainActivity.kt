package com.ankitpolar.pcdrop

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import java.net.Inet4Address
import java.net.NetworkInterface

class MainActivity : AppCompatActivity() {

    private var server: LocalServer? = null
    private lateinit var urlText: TextView
    private lateinit var statusText: TextView
    private lateinit var qrImage: ImageView
    private val port = 8000

    private val pickFilesLauncher =
        registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
            if (!uris.isNullOrEmpty()) {
                server?.setFiles(uris)
                statusText.text = "Ready to share ${uris.size} file(s). Other phone can tap Save now."
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        super.onCreate(savedInstanceState)
        window.statusBarColor = Color.parseColor("#09090b")
        window.navigationBarColor = Color.parseColor("#09090b")

        val root = ScrollView(this).apply { setBackgroundColor(Color.parseColor("#09090b")) }
        val col = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(48, 72, 48, 64)
        }
        root.addView(col)

        val title = TextView(this).apply {
            text = "PC Drop Mobile"
            textSize = 24f
            setTextColor(Color.parseColor("#f4f4f5"))
            setTypeface(null, android.graphics.Typeface.BOLD)
        }
        val sub = TextView(this).apply {
            text = "Direct Phone ↔ Phone (No PC Required)"
            textSize = 13f
            setTextColor(Color.parseColor("#a1a1aa"))
            setPadding(0, 8, 0, 32)
        }

        qrImage = ImageView(this).apply {
            layoutParams = LinearLayout.LayoutParams(560, 560)
            setPadding(24, 24, 24, 24)
            background = GradientDrawable().apply {
                setColor(Color.WHITE)
                cornerRadius = 32f
            }
        }

        urlText = TextView(this).apply {
            textSize = 16f
            setTextColor(Color.parseColor("#38bdf8"))
            setTypeface(null, android.graphics.Typeface.BOLD)
            setPadding(0, 28, 0, 24)
        }

        val pickBtn = Button(this).apply {
            text = "Pick Files to Share"
            setTextColor(Color.WHITE)
            isAllCaps = false
            textSize = 15f
            background = GradientDrawable().apply {
                setColor(Color.parseColor("#6366f1"))
                cornerRadius = 24f
            }
            setPadding(48, 28, 48, 28)
            setOnClickListener { pickFilesLauncher.launch(arrayOf("*/*")) }
        }

        statusText = TextView(this).apply {
            text = "Received files save to Downloads/PC Drop"
            textSize = 13f
            setTextColor(Color.parseColor("#10b981"))
            gravity = Gravity.CENTER
            setPadding(0, 28, 0, 0)
        }

        col.addView(title)
        col.addView(sub)
        col.addView(qrImage)
        col.addView(urlText)
        col.addView(pickBtn)
        col.addView(statusText)
        setContentView(root)

        startServer()
    }

    private fun startServer() {
        val ip = getLocalIpAddress()
        val link = "http://$ip:$port/"
        urlText.text = link
        qrImage.setImageBitmap(generateQr(link))
        server = LocalServer(this, port) { msg ->
            runOnUiThread { statusText.text = msg }
        }.apply {
            try { start() } catch (e: Exception) { statusText.text = "Server error: ${e.message}" }
        }
    }

    private fun getLocalIpAddress(): String {
        val interfaces = NetworkInterface.getNetworkInterfaces() ?: return "127.0.0.1"
        for (intf in interfaces) {
            if (!intf.isUp || intf.isLoopback) continue
            for (addr in intf.inetAddresses) {
                if (!addr.isLoopbackAddress && addr is Inet4Address) {
                    val host = addr.hostAddress ?: continue
                    if (host.startsWith("192.168.") || host.startsWith("10.") || host.startsWith("172.")) {
                        return host
                    }
                }
            }
        }
        return "127.0.0.1"
    }

    private fun generateQr(content: String): Bitmap {
        val size = 512
        val bits = QRCodeWriter().encode(content, BarcodeFormat.QR_CODE, size, size)
        val bmp = Bitmap.createBitmap(size, size, Bitmap.Config.RGB_565)
        for (x in 0 until size) {
            for (y in 0 until size) {
                bmp.setPixel(x, y, if (bits[x, y]) Color.parseColor("#09090b") else Color.WHITE)
            }
        }
        return bmp
    }

    override fun onDestroy() {
        server?.stop()
        super.onDestroy()
    }
}