package com.perchikhot.novagame

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.net.Uri
import android.graphics.Color
import android.graphics.Bitmap
import android.view.Gravity
import android.widget.*
import android.view.ViewGroup

class GalleryActivity : Activity() {
    private val prefs by lazy { getSharedPreferences("gallery",MODE_PRIVATE) }
    private lateinit var list: LinearLayout
    private var visibleCount=24
    private var savedVisibleCount=50
    private var fullscreenOpen=false
    private var favoritesOnly=false
    private val favoritePrefs by lazy { getSharedPreferences("gallery_favorites", MODE_PRIVATE) }
    private fun isFavorite(key:String):Boolean = favoritePrefs.getBoolean(key,false)
    private fun toggleFavorite(key:String) {
        favoritePrefs.edit().putBoolean(key,!isFavorite(key)).apply()
        draw()
    }
    private fun fileKey(file:java.io.File):String = "file:${file.absolutePath}"
    private fun uriKey(uri:Uri):String = "uri:$uri"
    private val groupPrefs by lazy {getSharedPreferences("image_groups",MODE_PRIVATE)}
    private fun groupOf(name:String)=groupPrefs.getString(name,name.substringBeforeLast(".")) ?: name

    // Bound decoded bitmaps by dimensions, not just a fixed sample factor:
    // very large camera images must not exhaust memory in the gallery.
    private fun boundedSample(width:Int,height:Int,requested:Int):Int {
        var sample=requested.coerceAtLeast(1)
        while(width/sample>1600 || height/sample>1600) sample*=2
        return sample
    }
    private fun sampledImage(uri:Uri, sampleSize:Int):android.graphics.Bitmap? =
        try {
            val bounds=android.graphics.BitmapFactory.Options().apply {inJustDecodeBounds=true}
            contentResolver.openInputStream(uri)?.use {stream ->
                android.graphics.BitmapFactory.decodeStream(stream,null,bounds)
            }
            if(bounds.outWidth<=0 || bounds.outHeight<=0) null else {
                val options=android.graphics.BitmapFactory.Options().apply {
                    inSampleSize=boundedSample(bounds.outWidth,bounds.outHeight,sampleSize)
                }
                contentResolver.openInputStream(uri)?.use {stream ->
                    android.graphics.BitmapFactory.decodeStream(stream,null,options)
                }
            }
        } catch (_:Exception) { null }
    private fun sampledFile(file:java.io.File, sampleSize:Int):android.graphics.Bitmap? =
        try {
            val bounds=android.graphics.BitmapFactory.Options().apply {inJustDecodeBounds=true}
            android.graphics.BitmapFactory.decodeFile(file.absolutePath,bounds)
            if(bounds.outWidth<=0 || bounds.outHeight<=0) null else {
                android.graphics.BitmapFactory.decodeFile(file.absolutePath,
                    android.graphics.BitmapFactory.Options().apply {
                        inSampleSize=boundedSample(bounds.outWidth,bounds.outHeight,sampleSize)
                    })
            }
        } catch (_:Exception) { null }

    private fun previewPhoto(uri: Uri, bitmap: Bitmap?) {
        val frame = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.BLACK)
        }
        frame.addView(ImageView(this).apply {
            scaleType = ImageView.ScaleType.FIT_CENTER
            if (bitmap != null) setImageBitmap(bitmap)
            else setImageResource(android.R.drawable.ic_menu_report_image)
            contentDescription = "Вернуться в галерею"
            setOnClickListener { draw() }
        }, LinearLayout.LayoutParams(-1, 0, 1f))
        if (bitmap != null) {
            frame.addView(Button(this).apply {
                text = "🧩 Собрать пазл"
                setOnClickListener {
                    // Same-app activity: use the local URI as an extra, not
                    // an external share or a copy of the image.
                    startActivity(Intent(this@GalleryActivity, MainActivity::class.java).apply {
                        putExtra("mode", "puzzle")
                        putExtra(PuzzlePhoto.EXTRA_URI, uri.toString())
                    })
                }
            })
        }
        fullscreenOpen = true
        setContentView(frame)
    }

    private fun saved(): MutableList<String> = prefs.getString("uris","")!!.split("\n").filter { it.isNotBlank() }.toMutableList()
    private fun save(items:List<String>) { prefs.edit().putString("uris",items.joinToString("\n")).apply() }
    override fun onCreate(savedInstanceState:Bundle?) { super.onCreate(savedInstanceState); draw() }
    private fun draw() {
        fullscreenOpen=false
        val scroll=ScrollView(this).apply { setBackgroundColor(Color.rgb(9,17,39)) }
        list=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL;setPadding(18,20,18,20) }
        scroll.addView(list);setContentView(scroll)
        val local=ImageLibrary.imported(this)
        val savedItems=saved().filter { !favoritesOnly || isFavorite(uriKey(Uri.parse(it))) }
        val filteredLocal=local.filter { !favoritesOnly || isFavorite(fileKey(it)) }
        list.addView(Button(this).apply {
            text=if(favoritesOnly) "★ Избранное — показать все" else "☆ Только избранное"
            setOnClickListener { favoritesOnly=!favoritesOnly;draw() }
        })
        val savedHeading=TextView(this).apply {
            text="С ТЕЛЕФОНА • ${savedItems.size} изображений"
            textSize=19f;setTextColor(Color.WHITE);setPadding(0,16,0,12)
        }
        val heading=TextView(this).apply { text="Галерея • ${savedItems.size+filteredLocal.size} изображений";textSize=24f;setTextColor(Color.WHITE) }
        list.addView(heading)
        if (filteredLocal.isNotEmpty() || savedItems.isNotEmpty()) {
            list.addView(Button(this).apply {
                text="🎲 Случайное изображение"
                setOnClickListener {
                    // Both imported and user-selected photos can appear here.
                    val candidates=filteredLocal.map { Uri.fromFile(it) } + savedItems.map { Uri.parse(it) }
                    // Persisted URIs may become unavailable after a file is moved.
                    // Try other images instead of failing on the first random pick.
                    val photo = candidates.shuffled().asSequence()
                        .mapNotNull { uri -> sampledImage(uri, 4)?.let { uri to it } }
                        .firstOrNull()
                    if (photo == null) {
                        Toast.makeText(this@GalleryActivity, "Изображение недоступно", Toast.LENGTH_SHORT).show()
                    } else {
                        previewPhoto(photo.first, photo.second)
                    }
                }
            })
        }
        list.addView(Button(this).apply { text="Добавить изображения с телефона";setOnClickListener {
            val intent=Intent(Intent.ACTION_OPEN_DOCUMENT).apply { type="image/*";addCategory(Intent.CATEGORY_OPENABLE);putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION) }
            startActivityForResult(intent,42)
        } })
        list.addView(TextView(this).apply {text="Файлы остаются на телефоне. Для импорта ZIP сначала распакуй архив в папку с изображениями.";setTextColor(Color.LTGRAY);setPadding(0,12,0,16)})
        if(savedItems.isNotEmpty()) list.addView(Button(this).apply {
            text="↓ К изображениям с телефона (${savedItems.size})"
            setOnClickListener { savedHeading.post { scroll.smoothScrollTo(0,savedHeading.top) } }
        })
        if(filteredLocal.isNotEmpty()) {
            val groups=filteredLocal.groupBy {groupOf(it.name)}.toSortedMap()
            list.addView(TextView(this).apply {
                text="ПЕРСОНАЖИ • ${groups.size} героинь / ${filteredLocal.size} изображений"
                textSize=19f;setTextColor(Color.WHITE);setPadding(0,16,0,12)
            })
            groups.entries.take(visibleCount).forEach { (name,photos) ->
                val section=LinearLayout(this).apply {
                    orientation=LinearLayout.VERTICAL;setPadding(8,12,8,12)
                    setBackgroundColor(Color.rgb(23,33,62))
                }
                val title=TextView(this).apply {
                    text="$name • ${photos.size} фото";textSize=19f;setTextColor(Color.WHITE)
                    setPadding(8,4,8,8)
                }
                section.addView(title)
                val cover=ImageView(this).apply {
                    scaleType=ImageView.ScaleType.CENTER_CROP
                    setImageBitmap(sampledFile(photos.first(),8))
                }
                section.addView(cover,LinearLayout.LayoutParams(-1,220))
                val gallery=LinearLayout(this).apply {orientation=LinearLayout.VERTICAL;visibility=android.view.View.GONE}
                // Decode at most 24 thumbnails per tap to avoid exhausting
                // memory when a character has hundreds of imported photos.
                var loadedPhotos=0
                fun populateGallery() {
                val batch=photos.drop(loadedPhotos).take(24)
                batch.forEach {file ->
                    val photo=ImageView(this).apply {
                        scaleType=ImageView.ScaleType.CENTER_CROP
                        setImageBitmap(sampledFile(file,8))
                        setOnClickListener {
                            previewPhoto(Uri.fromFile(file), sampledFile(file, 2))
                        }
                    }
                    gallery.addView(photo,LinearLayout.LayoutParams(-1,260))
                    gallery.addView(Button(this).apply {
                        text=if(isFavorite(fileKey(file))) "★ Убрать из избранного" else "☆ В избранное"
                        setOnClickListener { toggleFavorite(fileKey(file)) }
                    })
                    gallery.addView(Button(this).apply {
                        text="Переместить изображение"
                        setOnClickListener {
                            val options=(listOf("＋ Новая героиня")+groups.keys.filter {it!=name}).toTypedArray()
                            android.app.AlertDialog.Builder(this@GalleryActivity)
                                .setTitle("К какому персонажу относится фото?")
                                .setItems(options) {_,which ->
                                    if(which==0) {
                                        val field=EditText(this@GalleryActivity).apply {hint="Имя героини";setSingleLine(true)}
                                        android.app.AlertDialog.Builder(this@GalleryActivity).setTitle("Новая героиня")
                                            .setView(field).setPositiveButton("Сохранить") {_,_->
                                                val entered=field.text.toString().trim()
                                                if(entered.isNotEmpty()) {groupPrefs.edit().putString(file.name,entered).apply();draw()}
                                            }.setNegativeButton("Отмена",null).show()
                                    } else {groupPrefs.edit().putString(file.name,options[which]).apply();draw()}
                                }.setNegativeButton("Отмена",null).show()
                        }
                    })
                }
                loadedPhotos+=batch.size
                if(loadedPhotos<photos.size) {
                    gallery.addView(Button(this).apply {
                        text="Показать ещё 24 фото (${photos.size-loadedPhotos} осталось)"
                        setOnClickListener {
                            gallery.removeView(this)
                            populateGallery()
                        }
                    })
                }
                }
                section.addView(Button(this).apply {
                    text="Открыть изображения (${photos.size})"
                    setOnClickListener {
                        if (gallery.childCount == 0) populateGallery()
                        gallery.visibility=if(gallery.visibility==android.view.View.VISIBLE) android.view.View.GONE else android.view.View.VISIBLE
                        text=if(gallery.visibility==android.view.View.VISIBLE) "Свернуть" else "Открыть изображения (${photos.size})"
                    }
                })
                section.addView(Button(this).apply {
                    text="Переименовать героиню"
                    setOnClickListener {
                        val field=EditText(this@GalleryActivity).apply {setText(name);setSingleLine(true)}
                        android.app.AlertDialog.Builder(this@GalleryActivity).setTitle("Имя персонажа")
                            .setView(field).setPositiveButton("Сохранить") {_,_->
                                val newName=field.text.toString().trim()
                                if(newName.isNotEmpty()) {
                                    val editor=groupPrefs.edit()
                                    photos.forEach {editor.putString(it.name,newName)}
                                    editor.apply();draw()
                                }
                            }.setNegativeButton("Отмена",null).show()
                    }
                })
                section.addView(gallery)
                list.addView(section)
            }
            if(visibleCount<groups.size) list.addView(Button(this).apply {
                text="Показать ещё 24 персонажа";setOnClickListener {visibleCount+=24;draw()}
            })
        }
        if(savedItems.isNotEmpty()) list.addView(savedHeading)
        savedItems.take(savedVisibleCount).forEachIndexed { index, value ->
            val uri=Uri.parse(value)
            val row=LinearLayout(this).apply { orientation=LinearLayout.HORIZONTAL;gravity=Gravity.CENTER_VERTICAL }
            val image=ImageView(this).apply {
                layoutParams=LinearLayout.LayoutParams(180,180)
                scaleType=ImageView.ScaleType.CENTER_CROP
                val preview=sampledImage(uri,8)
                if(preview!=null) setImageBitmap(preview) else setImageResource(android.R.drawable.ic_menu_report_image)
                setOnClickListener {
                    previewPhoto(uri, sampledImage(uri, 2))
                }
            }
            row.addView(image)
            row.addView(Button(this).apply {
                text=if(isFavorite(uriKey(uri))) "★" else "☆"
                contentDescription=if(isFavorite(uriKey(uri))) "Убрать из избранного" else "В избранное"
                setOnClickListener { toggleFavorite(uriKey(uri)) }
            })
            row.addView(Button(this).apply {text="Удалить #${index+1}";setOnClickListener {val items=saved();items.remove(value);save(items);draw()} })
            list.addView(row)
        }
        if(savedVisibleCount<savedItems.size) list.addView(Button(this).apply {
            text="Показать ещё изображения (${savedItems.size-savedVisibleCount} осталось)"
            setOnClickListener {savedVisibleCount+=50;draw()}
        })
    }
    override fun onActivityResult(requestCode:Int,resultCode:Int,data:Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        if(requestCode!=42 || resultCode!=RESULT_OK || data==null) return
        val items=saved()
        val uris=mutableListOf<Uri>()
        data.data?.let {uris.add(it)}
        data.clipData?.let {clip->for(i in 0 until clip.itemCount) uris.add(clip.getItemAt(i).uri)}
        var unavailable = 0
        uris.distinctBy { it.toString() }.forEach { uri ->
            val persisted = try {
                contentResolver.takePersistableUriPermission(
                    uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
                true
            } catch (_: SecurityException) {
                false
            } catch (_: IllegalArgumentException) {
                false
            }
            val address = uri.toString()
            if (GalleryImportPolicy.shouldSave(address, persisted)) {
                if (address !in items) items.add(address)
            } else {
                unavailable++
            }
        }
        save(items)
        draw()
        if (unavailable > 0) {
            Toast.makeText(this,
                "Не удалось сохранить доступ к $unavailable изображениям. Выбери их через «Файлы».",
                Toast.LENGTH_LONG).show()
        }
    }
    @Deprecated("Deprecated in Java")
    override fun onBackPressed(){
        if(fullscreenOpen) draw() else super.onBackPressed()
    }
}
