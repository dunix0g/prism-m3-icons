package local.y700.prismicons

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

class AppFilterTest {

    private fun locateResDir(): File {
        val candidates = listOf(
            File("src/main/res"),
            File("app/src/main/res"),
            File("android/app/src/main/res"),
        )
        return candidates.firstOrNull { it.isDirectory }
            ?: error("Could not locate Android res directory from ${File(".").absolutePath}")
    }

    @Test
    fun appfilterEntriesResolveAndCalendarPrecedesItems() {
        val resDir = locateResDir()
        val appfilter = File(resDir, "xml/appfilter.xml")
        assertTrue("appfilter.xml must exist", appfilter.isFile)

        val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(appfilter)
        val root = doc.documentElement
        val nodes = root.childNodes

        var seenItem = false
        var hasZuiCalendar = false
        var itemCount = 0
        val anydpiDir = File(resDir, "drawable-anydpi-v26")

        for (i in 0 until nodes.length) {
            val node = nodes.item(i)
            if (node !is Element) continue
            when (node.tagName) {
                "calendar" -> {
                    assertFalse("<calendar> must precede <item>", seenItem)
                    val comp = node.getAttribute("component")
                    if (comp.contains("com.zui.calendar")) {
                        hasZuiCalendar = true
                    }
                    val prefix = node.getAttribute("prefix")
                    assertTrue("calendar_1.xml must exist", File(anydpiDir, "${prefix}1.xml").isFile)
                    assertTrue("calendar_31.xml must exist", File(anydpiDir, "${prefix}31.xml").isFile)
                }
                "item" -> {
                    seenItem = true
                    itemCount += 1
                    val drawable = node.getAttribute("drawable")
                    assertTrue(
                        "Missing adaptive-icon $drawable.xml",
                        File(anydpiDir, "$drawable.xml").isFile,
                    )
                }
            }
        }

        assertTrue("com.zui.calendar dynamic entry missing", hasZuiCalendar)
        assertTrue("Expected at least 90 icon mappings, got $itemCount", itemCount >= 90)
    }
}
