package com.perchikhot.novagame

import android.app.Activity
import android.os.Bundle
import android.content.Intent
import android.graphics.Color
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.drawable.GradientDrawable
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.widget.*
import java.io.File
import com.perchikhot.novagame.MenuRoute.Page

class MenuActivity:Activity() {
    private val handler=Handler(Looper.getMainLooper())
    // Two workers keep the shop responsive without decoding 90 thumbnails at once.
    private val previewExecutor=java.util.concurrent.Executors.newFixedThreadPool(2)
    private lateinit var frame:FrameLayout
    private lateinit var background:ImageView
    private var route = MenuRoute()
    private var menuScroll: ScrollView? = null
    private var restoringScroll = false
    private var pictureIndex=0
    private var imageRequest=0
    private val prefs by lazy {getSharedPreferences("unlock_shop",MODE_PRIVATE)}
    private fun dp(n:Int)=(n*resources.displayMetrics.density).toInt()

    // Deterministic cosmic particles sit above user-selected backgrounds.
    // No photos are read or modified by this purely decorative layer.
    private class CosmicDust(context:android.content.Context):View(context) {
        private val random=java.util.Random(7717L)
        private val stars=List(76) {
            Triple(random.nextFloat(),random.nextFloat(),random.nextFloat())
        }
        private val paint=Paint(Paint.ANTI_ALIAS_FLAG)
        override fun onDraw(canvas:Canvas) {
            super.onDraw(canvas)
            val density=resources.displayMetrics.density
            for ((x,y,glow) in stars) {
                paint.color=Color.argb((35f+glow*125f).toInt(),190,165,255)
                canvas.drawCircle(x*width.toFloat(),y*height.toFloat(),
                    (if(glow>0.82f) 1.9f else 0.9f)*density,paint)
            }
        }
    }
    private val cycle=object:Runnable {
        override fun run() {
            if(!isFinishing && (route.current == Page.START || route.current == Page.MODES)) {
                changeBackground()
                handler.postDelayed(this,11000)
            }
        }
    }
    override fun onCreate(savedInstanceState:Bundle?) {
        super.onCreate(savedInstanceState)
        ImageLibrary.installBundled(this)
        route = MenuRoute.restore(savedInstanceState?.getStringArrayList("nova_menu_pages"),
            savedInstanceState?.getIntArray("nova_menu_scrolls"))
        renderPage()
        if (android.os.Build.VERSION.SDK_INT >= 33) {
            onBackInvokedDispatcher.registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, ::returnFromMenuPage
            )
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        rememberCurrentScroll()
        val saved = route.snapshot()
        outState.putStringArrayList("nova_menu_pages", ArrayList(saved.pages))
        outState.putIntArray("nova_menu_scrolls", saved.scrolls)
        super.onSaveInstanceState(outState)
    }

    private fun rememberCurrentScroll() {
        if (!restoringScroll) menuScroll?.let { route.rememberScroll(it.scrollY) }
    }

    private fun openMenuPage(page: Page) {
        rememberCurrentScroll()
        if (route.open(page)) renderPage()
    }

    private fun returnFromMenuPage() {
        if (route.back()) renderPage() else finish()
    }

    private fun refreshMenuPage() {
        rememberCurrentScroll()
        renderPage()
    }

    private fun renderPage() {
        when (route.current) {
            Page.START -> showStart()
            Page.MODES -> showModes()
            Page.JOURNEY -> showJourney()
            Page.PROTOTYPES -> showPrototypes()
            Page.SHOP -> showShop()
        }
        val scroll = menuScroll ?: return
        val previousY = route.scroll
        restoringScroll = true
        // Restore after the new page's ScrollView knows the content height.
        scroll.addOnLayoutChangeListener(object : View.OnLayoutChangeListener {
            override fun onLayoutChange(view: View, left: Int, top: Int, right: Int, bottom: Int,
                oldLeft: Int, oldTop: Int, oldRight: Int, oldBottom: Int) {
                view.removeOnLayoutChangeListener(this)
                if (scroll === menuScroll) {
                    scroll.scrollTo(0, previousY)
                    restoringScroll = false
                }
            }
        })
    }
    override fun onResume() {
        super.onResume()
        if (route.current == Page.JOURNEY) refreshMenuPage()
        handler.removeCallbacks(cycle)
        handler.postDelayed(cycle,11000)
    }
    override fun onDestroy() {
        handler.removeCallbacks(cycle)
        previewExecutor.shutdownNow()
        super.onDestroy()
    }
    override fun onPause() {
        handler.removeCallbacks(cycle)
        // Invalidate pending background decodes when leaving the game.
        imageRequest++
        background.animate().cancel()
        super.onPause()
    }
    private fun unlocked():List<File> {
        val images=ImageLibrary.imported(this)
        return images.filterIndexed {i,_ -> i==0 || prefs.getBoolean("image_$i",false)}
    }
    private fun changeBackground() {
        val files=unlocked()
        if(files.isEmpty()) {
            background.setBackgroundColor(Color.rgb(20,17,49))
            background.setImageDrawable(null)
            return
        }
        pictureIndex=(pictureIndex+1)%files.size
        val target=files[pictureIndex]
        val request=++imageRequest
        val targetView=background
        // Use the same bounded worker pool as the shop thumbnails instead of
        // spawning an unbounded thread on every background rotation.
        previewExecutor.execute {
            val bitmap=ImageSampling.decodePreview(target,1600)
            runOnUiThread {
                if(!isFinishing && !isDestroyed && request==imageRequest &&
                    targetView===background && bitmap!=null) {
                    targetView.animate().cancel()
                    targetView.animate().alpha(0.25f).setDuration(280).withEndAction {
                        // The user may have switched screens during the fade.
                        if(!isFinishing && !isDestroyed && request==imageRequest &&
                            targetView===background) {
                            targetView.setImageBitmap(bitmap)
                            targetView.animate().alpha(1f).setDuration(700).start()
                        }
                    }.start()
                }
            }
        }
    }
    private fun setup() {
        imageRequest++
        frame=FrameLayout(this)
        frame.setBackgroundColor(Color.rgb(10,12,36))
        background=ImageView(this).apply {scaleType=ImageView.ScaleType.CENTER_CROP}
        frame.addView(background,FrameLayout.LayoutParams(-1,-1))
        val shade=View(this).apply {
            background=GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                intArrayOf(0x55080B22,0x220C0C2C,0x99070A21.toInt()))
        }
        frame.addView(shade,FrameLayout.LayoutParams(-1,-1))
        frame.addView(CosmicDust(this),FrameLayout.LayoutParams(-1,-1))
        setContentView(frame)
        changeBackground()
    }
    private fun overlay():LinearLayout {
        val scroll=ScrollView(this).apply {isFillViewport=true}
        menuScroll = scroll
        frame.addView(scroll,FrameLayout.LayoutParams(-1,-1))
        return LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL
            gravity=Gravity.CENTER_HORIZONTAL
            setPadding(dp(24),dp(38),dp(24),dp(30))
            scroll.addView(this)
        }
    }
    private fun text(container:LinearLayout,value:String,size:Int=20):TextView {
        return TextView(this).apply {
            text=value;textSize=size.toFloat();setTextColor(Color.WHITE);gravity=Gravity.CENTER
            setShadowLayer(3f,0f,2f,Color.BLACK)
            setPadding(dp(6),dp(10),dp(6),dp(10))
            container.addView(this)
        }
    }
    private fun action(container:LinearLayout,title:String,subtitle:String="",onClick:()->Unit) {
        val item=LinearLayout(this).apply {
            orientation=LinearLayout.VERTICAL;gravity=Gravity.CENTER
            setPadding(dp(10),dp(10),dp(10),dp(10))
            background=GradientDrawable().apply {
                cornerRadius=dp(17).toFloat()
                setColor(0xA6222457.toInt())
                setStroke(dp(1),0xFF9684E7.toInt())
            }
            isFocusable=true
            elevation=dp(4).toFloat()
            setOnClickListener {
                animate().scaleX(.97f).scaleY(.97f).setDuration(110).withEndAction {
                    animate().scaleX(1f).scaleY(1f).setDuration(120).start()
                    onClick()
                }.start()
            }
        }
        text(item,title,21)
        if(subtitle.isNotBlank()) text(item,subtitle,13)
        container.addView(item,LinearLayout.LayoutParams(-1,-2).apply {bottomMargin=dp(13)})
    }
    private fun showStart() {
        setup()
        val col=overlay()
        col.addView(View(this),LinearLayout.LayoutParams(1,0,1f))
        text(col,"✦ NOVA GAME ✦",34)
        text(col,"ТВОЯ КОЛЛЕКЦИЯ • ТВОИ ИСТОРИИ",14)
        col.addView(View(this),LinearLayout.LayoutParams(1,dp(45)))
        action(col,"▶  ИГРАТЬ") {
            openMenuPage(Page.MODES)
        }
        action(col,"☄  ИСПЫТАНИЕ ДНЯ","Одна раскладка на Android и Windows • награда за победу") {
            if(unlocked().size < 2) {
                Toast.makeText(this,"Открой минимум два изображения для испытания",Toast.LENGTH_LONG).show()
            } else {
                startActivity(Intent(this,MainActivity::class.java)
                    .putExtra("mode","memory").putExtra("daily_today",true))
            }
        }
        action(col,"🎮  ТРИ ИГРОВЫХ ПРОТОТИПА","Попробуй разные ощущения от игры") {openMenuPage(Page.PROTOTYPES)}
        action(col,"✦  ПУТЬ КОЛЛЕКЦИОНЕРА","Уровни, звёзды и новые открытия") {openMenuPage(Page.JOURNEY)}
        action(col,"✦  МАГАЗИН ПЕРСОНАЖЕЙ") {openMenuPage(Page.SHOP)}
        action(col,"⚙  КОЛЛЕКЦИИ") {startActivity(Intent(this,FolderSettingsActivity::class.java))}
        action(col,"⏻  ВЫХОД") {finishAffinity()}
        col.addView(View(this),LinearLayout.LayoutParams(1,0,1f))
        text(col,"Фон меняется из открытых изображений",12)
    }
    private fun showPrototypes() {
        setup()
        val col=overlay()
        text(col,"ИСПЫТАТЕЛЬНАЯ ЛАБОРАТОРИЯ",27)
        text(col,"Три подхода к NOVA GAME. Попробуй каждый и выбери самый интересный.",16)
        action(col,"⚡ АРКАДА: ОХОТА ЗА КОМБО","30 элементов за 16 ходов") {
            startActivity(Intent(this,MainActivity::class.java).putExtra("mode","match3").putExtra("prototype","arcade"))
        }
        action(col,"🧠 ТАКТИКА: ПАМЯТЬ","Найди пары с минимальным числом ошибок") {
            startActivity(Intent(this,MainActivity::class.java).putExtra("mode","memory").putExtra("prototype","tactics"))
        }
        action(col,"✦ ОТКРЫТИЕ: ТРИ ЗВЕЗДЫ","Девять попыток, награда и изображение") {
            startActivity(Intent(this,MainActivity::class.java).putExtra("mode","reveal").putExtra("prototype","discovery"))
        }
        action(col,"← НАЗАД") {returnFromMenuPage()}
    }
    private fun showJourney() {
        setup()
        val col=overlay()
        text(col,"✦ ПУТЬ КОЛЛЕКЦИОНЕРА",28)
        val wins=getSharedPreferences("progress",MODE_PRIVATE).getInt("wins",0)
        val games=listOf(
            Triple("ФОТО-ПАЗЛЫ","puzzle","Собери изображение"),
            Triple("ПАМЯТЬ","memory","Найди все пары"),
            Triple("ТРИ В РЯД","match3","Создай комбинации"),
            Triple("НАЙДИ ОТЛИЧИЯ","differences","Проверь внимательность"),
            Triple("ОТКРОЙ ИЗОБРАЖЕНИЕ","reveal","Раскрой картинку")
        )
        text(col,"Пройдено заданий: $wins  •  Очки открывают новые фото",16)
        val wallet=getSharedPreferences("MainActivity",MODE_PRIVATE).getInt("score",0)
        val images=ImageLibrary.imported(this)
        val unlockedCount=images.indices.count { it==0 || prefs.getBoolean("image_$it",false) }
        text(col,"★ $wallet очков   •   🖼 $unlockedCount / ${images.size} изображений",16)
        val progressBar=ProgressBar(this,null,android.R.attr.progressBarStyleHorizontal).apply {
            max=5
            progress=wins%5
            progressTintList=android.content.res.ColorStateList.valueOf(0xFFDD80F5.toInt())
            progressBackgroundTintList=android.content.res.ColorStateList.valueOf(0x66444466)
        }
        col.addView(progressBar,LinearLayout.LayoutParams(-1,dp(9)).apply {bottomMargin=dp(10)})
        text(col,"До следующей серии: ${5-wins%5} уровней",14)
        text(col,"КАРТА ПРИКЛЮЧЕНИЯ",18)
        for(index in 0 until minOf(15,wins+5)) {
            val game=games[index%games.size]
            val available=index<=wins
            val completed=index<wins
            val icon=if(completed) "✓" else if(available) "▶" else "🔒"
            val title="$icon  ${index+1}. ${game.first}"
            val subtitle=if(completed) "Пройдено • + награда" else if(available) game.third else "Откроется после предыдущего уровня"
            action(col,title,subtitle) {
                if(available && !completed) {
                    startActivity(Intent(this,MainActivity::class.java).putExtra("mode",game.second).putExtra("journey",true))
                } else if(!available) Toast.makeText(this,"Сначала пройди уровень ${wins+1}",Toast.LENGTH_SHORT).show()
            }
        }
        action(col,"★ МАГАЗИН НАГРАД","Обменяй очки на изображения") {openMenuPage(Page.SHOP)}
        action(col,"← НАЗАД") {returnFromMenuPage()}
    }
    private fun showModes() {
        setup()
        val col=overlay()
        text(col,"ВЫБЕРИ РЕЖИМ",28)
        col.addView(View(this),LinearLayout.LayoutParams(1,dp(30)))
        val games=listOf(
            Triple("🧩  ФОТО-ПАЗЛЫ","Собери картинку","puzzle"),
            Triple("🃏  ПАМЯТЬ","Найди пары","memory"),
            Triple("💎  ТРИ В РЯД","Собирай комбинации в бесконечном режиме","match3"),
            Triple("🎯  ТРИ В РЯД: МИССИИ","Собери нужные камни за ограниченное число ходов","match3_missions"),
            Triple("🔎  НАЙДИ ОТЛИЧИЯ","Сравни изображения","differences"),
            Triple("✨  ОТКРЫТЬ ПЛИТКИ","Открывай фотографии","reveal")
        )
        action(col,"✦  ВВЕСТИ КОД ИСПЫТАНИЯ","Играй в раскладку друга без изменения рекордов") {
            val field=EditText(this).apply {
                hint="NOVA-20261101-P6"
                inputType=android.text.InputType.TYPE_CLASS_TEXT
                setSingleLine(true)
            }
            android.app.AlertDialog.Builder(this).setTitle("Код испытания")
                .setView(field)
                .setPositiveButton("Играть") { _,_ ->
                    try {
                        val code=field.text.toString().trim()
                        DailyMemoryLayout.parseShareCode(code)
                        startActivity(Intent(this,MainActivity::class.java)
                            .putExtra("mode","memory").putExtra("daily_code",code))
                    } catch (_: IllegalArgumentException) {
                        Toast.makeText(this,"Неверный код испытания",Toast.LENGTH_LONG).show()
                    } catch (_: java.time.DateTimeException) {
                        Toast.makeText(this,"Неверная дата испытания",Toast.LENGTH_LONG).show()
                    }
                }.setNegativeButton("Отмена",null).show()
        }
        games.forEach { (name,description,mode) ->
            action(col,name,description) {
                startActivity(Intent(this,MainActivity::class.java).putExtra("mode",mode))
            }
        }
        action(col,"★  МАГАЗИН ПЕРСОНАЖЕЙ") {openMenuPage(Page.SHOP)}
        action(col,"🖼  ГАЛЕРЕЯ") {startActivity(Intent(this,GalleryActivity::class.java))}
        action(col,"←  НАЗАД") {returnFromMenuPage()}
    }
    private fun showShop() {
        setup()
        val col=overlay()
        text(col,"МАГАЗИН ПЕРСОНАЖЕЙ",26)
        val points=getSharedPreferences("MainActivity",MODE_PRIVATE).getInt("score",0)
        text(col,"★ $points очков • Открой фото для фонов и игр",16)
        action(col,"←  НАЗАД") {returnFromMenuPage()}
        val files=ImageLibrary.imported(this)
        if(files.isEmpty()) {
            text(col,"Сначала импортируй ZIP через «Коллекции».",17)
            action(col,"📁  ИМПОРТИРОВАТЬ ZIP") {startActivity(Intent(this,FolderSettingsActivity::class.java))}
            return
        }
        val grid=GridLayout(this).apply {columnCount=3}
        col.addView(grid)
        files.take(90).forEachIndexed {index,file ->
            val open=index==0 || prefs.getBoolean("image_$index",false)
            val cell=LinearLayout(this).apply {
                orientation=LinearLayout.VERTICAL;gravity=Gravity.CENTER
                setPadding(dp(3),dp(3),dp(3),dp(8))
            }
            val preview=ImageView(this).apply {
                scaleType=ImageView.ScaleType.CENTER_CROP
                setBackgroundColor(0xFF27254D.toInt())
                if(open) {
                    previewExecutor.execute {
                        val thumbnail=ImageSampling.decodePreview(file,320)
                        runOnUiThread {
                            if(!isFinishing && !isDestroyed && route.current == Page.SHOP && thumbnail!=null)
                                setImageBitmap(thumbnail)
                        }
                    }
                }
            }
            cell.addView(preview,LinearLayout.LayoutParams(-1,dp(115)))
            val cost=100
            text(cell,if(open)"✓ Открыто" else "🔒 $cost ★",12)
            cell.setOnClickListener {
                if(open) {
                    android.app.AlertDialog.Builder(this).setTitle("Изображение №${index+1}")
                        .setMessage("Это изображение доступно в фонах и играх.")
                        .setPositiveButton("OK",null).show()
                } else {
                    val wallet=getSharedPreferences("MainActivity",MODE_PRIVATE)
                    val current=wallet.getInt("score",0)
                    if(current>=cost) {
                        wallet.edit().putInt("score",current-cost).apply()
                        prefs.edit().putBoolean("image_$index",true).apply()
                        refreshMenuPage()
                    } else Toast.makeText(this,"Недостаточно очков",Toast.LENGTH_SHORT).show()
                }
            }
            val width=(resources.displayMetrics.widthPixels-dp(48))/3
            grid.addView(cell,GridLayout.LayoutParams().apply {this.width=width;this.height=dp(162)})
        }
        if(files.size>90) text(col,"Пока показаны первые 90 изображений. Остальные добавим постранично.",13)
    }
    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        returnFromMenuPage()
    }
}
