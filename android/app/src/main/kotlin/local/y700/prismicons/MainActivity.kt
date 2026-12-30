package local.y700.prismicons

import android.app.Activity
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.BaseAdapter
import android.widget.GridView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import org.xmlpull.v1.XmlPullParser
import java.util.Locale

class MainActivity : Activity() {

    private data class IconEntry(val drawableName: String, val label: String, val resId: Int)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        val entries = loadIconEntries()
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(0xFF0F1117.toInt())
            setPadding(dp(20), dp(20), dp(20), dp(16))
        }

        // Header
        val title = TextView(this).apply {
            text = getString(R.string.app_name)
            setTextColor(0xFFF2F3F7.toInt())
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 22f)
            typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
        }
        val subtitle = TextView(this).apply {
            text = String.format(
                Locale.US,
                "AD-2 Blade Interlock · %d Dynamic Monet Icons",
                entries.size,
            )
            setTextColor(0xFF9EA4B8.toInt())
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f)
            setPadding(0, dp(3), 0, dp(12))
        }
        root.addView(title)
        root.addView(subtitle)

        // Live Monet token preview strip
        root.addView(buildTokenStrip())

        // Responsive unmasked icon grid
        val grid = GridView(this).apply {
            numColumns = GridView.AUTO_FIT
            columnWidth = dp(88)
            horizontalSpacing = dp(10)
            verticalSpacing = dp(12)
            stretchMode = GridView.STRETCH_SPACING_UNIFORM
            setPadding(0, dp(14), 0, dp(8))
            clipToPadding = false
            adapter = IconGridAdapter(entries)
        }
        val gridLp = LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            0,
            1f,
        )
        root.addView(grid, gridLp)

        setContentView(root)
    }

    private fun buildTokenStrip(): View {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = roundedBg(0xFF171A24.toInt(), 0xFF282E3F.toInt(), 12f)
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }
        val tokens = listOf(
            "Blade" to R.color.prism_blade,
            "Quartz" to R.color.prism_quartz_fill,
            "Rim" to R.color.prism_quartz_rim,
            "Core" to R.color.prism_core,
        )
        for ((name, colorRes) in tokens) {
            val resolved = getColor(colorRes)
            val chip = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(6), 0, dp(12), 0)
            }
            val dot = View(this).apply {
                background = GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(resolved)
                    setStroke(dp(1), 0x44FFFFFF)
                }
            }
            chip.addView(dot, LinearLayout.LayoutParams(dp(14), dp(14)))
            val label = TextView(this).apply {
                text = String.format(Locale.US, "%s #%06X", name, resolved and 0xFFFFFF)
                setTextColor(0xFFD5DAE8.toInt())
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
                typeface = Typeface.MONOSPACE
                setPadding(dp(6), 0, 0, 0)
            }
            chip.addView(label)
            row.addView(chip)
        }
        return row
    }

    private fun loadIconEntries(): List<IconEntry> {
        val seen = LinkedHashSet<String>()
        val items = ArrayList<IconEntry>()
        try {
            val parser = resources.getXml(R.xml.drawable)
            var event = parser.eventType
            while (event != XmlPullParser.END_DOCUMENT) {
                if (event == XmlPullParser.START_TAG && parser.name == "item") {
                    val raw = parser.getAttributeValue(null, "drawable") ?: ""
                    if (raw.isNotEmpty() && seen.add(raw)) {
                        val fgName = if (raw.startsWith("ic_")) "fg_" + raw.removePrefix("ic_") else "fg_$raw"
                        val fgId = resources.getIdentifier(fgName, "drawable", packageName)
                        val resId = if (fgId != 0) fgId else resources.getIdentifier(raw, "drawable", packageName)
                        if (resId != 0) {
                            val label = raw.removePrefix("ic_").replace('_', ' ')
                            items.add(IconEntry(raw, label, resId))
                        }
                    }
                }
                event = parser.next()
            }
            parser.close()
        } catch (_: Exception) {
            // Fallback to self icon if xml is unavailable
            items.add(IconEntry("ic_prism_self", "prism self", R.drawable.ic_prism_self))
        }
        return items
    }

    private inner class IconGridAdapter(private val items: List<IconEntry>) : BaseAdapter() {
        override fun getCount(): Int = items.size
        override fun getItem(position: Int): Any = items[position]
        override fun getItemId(position: Int): Long = position.toLong()

        override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
            val item = items[position]
            val card = (convertView as? LinearLayout) ?: LinearLayout(this@MainActivity).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_HORIZONTAL
                background = roundedBg(0xFF171A24.toInt(), 0xFF252B3B.toInt(), 14f)
                setPadding(dp(6), dp(10), dp(6), dp(8))
                val img = ImageView(this@MainActivity).apply {
                    id = android.R.id.icon
                    scaleType = ImageView.ScaleType.FIT_CENTER
                }
                addView(img, LinearLayout.LayoutParams(dp(56), dp(56)))
                val txt = TextView(this@MainActivity).apply {
                    id = android.R.id.text1
                    setTextColor(0xFFC2C8DA.toInt())
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 10.5f)
                    gravity = Gravity.CENTER
                    maxLines = 1
                    setPadding(0, dp(4), 0, 0)
                }
                addView(txt, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
            }

            card.findViewById<ImageView>(android.R.id.icon).setImageResource(item.resId)
            card.findViewById<TextView>(android.R.id.text1).text = item.label
            return card
        }
    }

    private fun roundedBg(fillColor: Int, strokeColor: Int, radiusDp: Float): GradientDrawable {
        return GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            setColor(fillColor)
            setStroke(dp(1), strokeColor)
            cornerRadius = dp(radiusDp.toInt()).toFloat()
        }
    }

    private fun dp(value: Int): Int {
        return TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value.toFloat(),
            resources.displayMetrics,
        ).toInt()
    }
}
