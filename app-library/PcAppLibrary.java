package com.android.launcher3.allapps;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.LauncherApps;
import android.content.res.TypedArray;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.provider.Settings;
import android.text.TextUtils;
import android.util.Log;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewParent;
import android.widget.LinearLayout;
import android.widget.TextView;
import androidx.recyclerview.widget.RecyclerView;
import androidx.recyclerview.widget.RecyclerView$ItemDecoration;
import androidx.recyclerview.widget.RecyclerView$State;
import com.android.launcher3.BubbleTextView;
import com.android.launcher3.model.data.AppInfo;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.WeakHashMap;

/**
 * All apps as an App Library, after the iPad's: a square tile per category with three of its apps and a
 * cluster of four more that opens the whole category, its name under the tile; "Recently added" first.
 *
 * A switch at the top picks the view: each category as a card of icons, the tiles, or the alphabetical list.
 *
 * Hooked from AlphabeticalAppsList.addAppsWithSections (builds the list) and BaseAllAppsAdapter's
 * onCreateViewHolder and onBindViewHolder (switch, tiles and titles).
 */
public final class PcAppLibrary {
    private static final String TAG = "PcAppLibrary";

    /** Bit 8, the divider's, makes AlphabeticalAppsList start a new row of icons after these. */
    public static final int VIEW_TYPE_TITLE = (1 << 20) | 8;
    public static final int VIEW_TYPE_TILES = (1 << 21) | 8;
    public static final int VIEW_TYPE_SWITCH = (1 << 22) | 8;

    /** The views, as stored; until one is picked, `settings put global pc_app_library N` picks the default. */
    private static final int MODE_ALPHABETICAL = 0, MODE_TILES = 1, MODE_CARDS = 2;
    private static final int[] MODES = {MODE_CARDS, MODE_TILES, MODE_ALPHABETICAL};
    private static final String[] MODE_IT = {"Categorie", "Riquadri", "A–Z"};
    private static final String[] MODE_EN = {"Categories", "Tiles", "A–Z"};

    private static final int SOCIAL = 0, PRODUCTIVITY = 1, INTERNET = 2, GAMES = 3, VIDEO = 4, AUDIO = 5,
            IMAGES = 6, MAPS = 7, NEWS = 8, LINUX = 9, STORES = 10, UTILITIES = 11, SYSTEM = 12,
            ACCESSIBILITY = 13, OTHER = 14, RECENT = 15, COUNT = 16;

    private static final String[] TITLE_IT = {"Social e comunicazione", "Produttività e finanza", "Internet",
            "Giochi", "Film e video", "Musica e audio", "Foto e immagini", "Mappe e navigazione",
            "Notizie e lettura", "App Linux", "Negozi di app", "Utilità", "Sistema", "Accessibilità", "Altro",
            "Aggiunte di recente"};
    private static final String[] TITLE_EN = {"Social & communication", "Productivity & finance", "Internet",
            "Games", "Movies & video", "Music & audio", "Photos & images", "Maps & navigation",
            "News & reading", "Linux apps", "App stores", "Utilities", "System", "Accessibility", "Other",
            "Recently added"};
    private static final String[] SHORT_IT = {"Social", "Produttività", "Internet", "Giochi", "Video", "Musica",
            "Foto", "Mappe", "Notizie", "Linux", "Negozi", "Utilità", "Sistema", "Accessibilità", "Altro",
            "Recenti"};
    private static final String[] SHORT_EN = {"Social", "Productivity", "Internet", "Games", "Video", "Music",
            "Photos", "Maps", "News", "Linux", "Stores", "Utilities", "System", "Accessibility", "Other",
            "Recent"};

    /** This build's own apps and a few common ones whose package name says little. */
    private static final HashMap<String, Integer> KNOWN = new HashMap<>();
    static {
        KNOWN.put("org.lineageos.pcwayland", LINUX);
        KNOWN.put("org.lineageos.pcviewer", IMAGES);
        KNOWN.put("org.lineageos.pctexteditor", PRODUCTIVITY);
        KNOWN.put("org.lineageos.pcfiles", UTILITIES);
        KNOWN.put("org.lineageos.twelve", AUDIO);
        KNOWN.put("org.lineageos.audiofx", AUDIO);
        KNOWN.put("org.lineageos.etar", PRODUCTIVITY);
        KNOWN.put("org.lineageos.aperture", IMAGES);
        KNOWN.put("org.lineageos.glimpse", IMAGES);
        KNOWN.put("org.lineageos.jelly", INTERNET);
        KNOWN.put("com.android.chrome", INTERNET);
        KNOWN.put("org.lineageos.recorder", AUDIO);
        KNOWN.put("com.android.settings", SYSTEM);
        KNOWN.put("com.android.vending", STORES);
        KNOWN.put("com.android.calculator2", UTILITIES);
        KNOWN.put("com.android.deskclock", UTILITIES);
        KNOWN.put("com.google.android.gm", SOCIAL);
        KNOWN.put("com.google.android.googlequicksearchbox", INTERNET);
        KNOWN.put("com.google.android.apps.googleassistant", UTILITIES);
        KNOWN.put("com.google.android.apps.nbu.files", UTILITIES);
        KNOWN.put("com.google.android.inputmethod.latin", SYSTEM);
        KNOWN.put("org.thoughtcrime.securesms", SOCIAL);
        KNOWN.put("im.vector.app", SOCIAL);
        KNOWN.put("com.microsoft.emmx", INTERNET);
    }

    /** Checked in this order against the package name. */
    private static final int[] KEYWORD_CATEGORY = {STORES, INTERNET, SOCIAL, MAPS, NEWS, GAMES, VIDEO, AUDIO,
            IMAGES, PRODUCTIVITY, SYSTEM, UTILITIES};
    private static final String[][] KEYWORDS = {
        {"fdroid", "uptodown", "aurora", "apkpure", "apkmirror", "appgallery"},
        {"chrome", "chromium", "firefox", "fennec", "browser", "brave", "opera", "duckduckgo", "vivaldi"},
        {"whatsapp", "telegram", "discord", "signal", "messag", "mms", "dialer", "contacts", "instagram",
            "facebook", "twitter", "reddit", "mastodon", "tusky", "mail", "outlook", "thunderbird", "k9",
            "teams", "slack", "skype", "zoom", "meet", "jitsi", "tiktok", "linkedin", "snapchat", "viber"},
        {"maps", "navigation", "osmand", "waze"},
        {"news", "rss", "feedly", "reader", "kindle", "magazine", "wikipedia"},
        {"game", "chess", "callofduty", "activision", "supertuxkart", "minecraft", "mojang", "roblox",
            "supercell", "rovio", "gameloft", "mihoyo", "hoyoverse", "pubg", "tencent.ig", "ubisoft", "zynga",
            "nintendo", "com.ea.", "com.king."},
        {"video", "youtube", "netflix", "stremio", "vlc", "player", "primevideo", "disney", "twitch", "kodi",
            "plex", "jellyfin", "newpipe", "raiplay", "mediaset", "dazn", "crunchyroll"},
        {"music", "spotify", "audio", "radio", "podcast", "deezer", "soundcloud", "tidal", "shazam", "audible"},
        {"camera", "gallery", "photo", "snapseed", "lightroom", "picsart", "canva", "gimp", "image", "krita"},
        {"docs", "drive", "office", "sheets", "slides", "calendar", "notes", "keep", "todo", "tasks", "editor",
            "pdf", "stocks", "bank", "finance", "wallet", "paypal", "invest", "trading", "word", "excel",
            "powerpoint", "onenote", "notion", "obsidian", "evernote", "trello"},
        {"settings", "terminal", "termux", "inputmethod", "inputcheck", "diagnostic", "taskmanager", "keymapper",
            "magisk", "shizuku", "org.lineageos.pc"},
        {"rdp", "remote", "vnc", "calculator", "clock", "files", "filemanager", "assistant", "scanner",
            "translate", "weather", "flashlight", "authenticator", "vpn"},
    };

    /** The order of the tiles, after Recently added. */
    private static final int[] ORDER = {SOCIAL, PRODUCTIVITY, INTERNET, GAMES, VIDEO, AUDIO, IMAGES, MAPS, NEWS,
            LINUX, STORES, UTILITIES, SYSTEM, ACCESSIBILITY, OTHER};

    /** Apps installed in the last RECENT_DAYS days, newest first, are Recently added. */
    private static final long RECENT_DAYS = 30;
    private static final int RECENT_MAX = 24;

    /** Per package: category, whether a system app, first install time. */
    private static final HashMap<String, long[]> sPackages = new HashMap<>();
    /** The category each list shows opened, if any. */
    private static final WeakHashMap<AlphabeticalAppsList, Integer> sOpen = new WeakHashMap<>();
    private static final WeakHashMap<RecyclerView, Boolean> sWatched = new WeakHashMap<>();
    /** The lists built so far, the taskbar's and the home screen's, to rebuild when the view changes. */
    private static final WeakHashMap<AlphabeticalAppsList, Boolean> sLists = new WeakHashMap<>();

    private PcAppLibrary() {}

    private static boolean italian() {
        return "it".equals(Locale.getDefault().getLanguage());
    }

    private static String title(int category) {
        return (italian() ? TITLE_IT : TITLE_EN)[category];
    }

    private static String shortTitle(int category) {
        return (italian() ? SHORT_IT : SHORT_EN)[category];
    }

    /** A title over a category's apps: an opened category's, which closes it, or a card's. */
    static final class Title extends BaseAllAppsAdapter$AdapterItem {
        final int category;
        final CharSequence title;
        final boolean opened;

        Title(int category, CharSequence title, boolean opened) {
            super(VIEW_TYPE_TITLE);
            this.category = category;
            this.title = title;
            this.opened = opened;
        }

        @Override
        public boolean isSameAs(BaseAllAppsAdapter$AdapterItem other) {
            return other instanceof Title && ((Title) other).category == category;
        }

        @Override
        public boolean isContentSame(BaseAllAppsAdapter$AdapterItem other) {
            return other instanceof Title && TextUtils.equals(((Title) other).title, title)
                    && ((Title) other).opened == opened;
        }
    }

    /** The switch between the views. */
    static final class Switch extends BaseAllAppsAdapter$AdapterItem {
        final int mode;

        Switch(int mode) {
            super(VIEW_TYPE_SWITCH);
            this.mode = mode;
        }

        @Override
        public boolean isSameAs(BaseAllAppsAdapter$AdapterItem other) {
            return other instanceof Switch;
        }

        @Override
        public boolean isContentSame(BaseAllAppsAdapter$AdapterItem other) {
            return other instanceof Switch && ((Switch) other).mode == mode;
        }
    }

    /** A row of category tiles. */
    static final class TileRow extends BaseAllAppsAdapter$AdapterItem {
        final int columns;
        final int[] categories;
        final ArrayList<List<AppInfo>> apps;

        TileRow(int columns, int[] categories, ArrayList<List<AppInfo>> apps) {
            super(VIEW_TYPE_TILES);
            this.columns = columns;
            this.categories = categories;
            this.apps = apps;
        }

        @Override
        public boolean isSameAs(BaseAllAppsAdapter$AdapterItem other) {
            return other instanceof TileRow && java.util.Arrays.equals(((TileRow) other).categories, categories);
        }

        @Override
        public boolean isContentSame(BaseAllAppsAdapter$AdapterItem other) {
            if (!(other instanceof TileRow) || ((TileRow) other).columns != columns) return false;
            for (int i = 0; i < apps.size(); i++) {
                List<AppInfo> a = apps.get(i), b = ((TileRow) other).apps.get(i);
                if (a.size() != b.size()) return false;
                for (int j = 0; j < Math.min(a.size(), 7); j++) {
                    if (a.get(j) != b.get(j)) return false;
                }
            }
            return true;
        }
    }

    /**
     * Adds apps, the main list's only, as the App Library: returns the next position, or -1 to leave it to
     * addAppsWithSections.
     */
    public static int addApps(AlphabeticalAppsList list, List apps, int position) {
        try {
            if (apps != list.mApps || apps.isEmpty()) return -1;
            Context context = list.mActivityContext.asContext();
            int mode = mode(context);
            sLists.put(list, Boolean.TRUE);

            ArrayList<List<AppInfo>> groups = new ArrayList<>();
            for (int i = 0; i < COUNT; i++) groups.add(new ArrayList<AppInfo>());
            final HashMap<AppInfo, Long> installed = new HashMap<>();
            long since = System.currentTimeMillis() - RECENT_DAYS * 24 * 3600 * 1000;
            for (Object o : apps) {
                AppInfo app = (AppInfo) o;
                long[] p = describe(context, app);
                groups.get((int) p[0]).add(app);
                if (p[1] == 0 && p[2] > since) {
                    groups.get(RECENT).add(app);
                    installed.put(app, p[2]);
                }
            }
            List<AppInfo> recent = groups.get(RECENT);
            Collections.sort(recent, new Comparator<AppInfo>() {
                @Override
                public int compare(AppInfo a, AppInfo b) {
                    return Long.compare(installed.get(b), installed.get(a));
                }
            });
            if (recent.size() > RECENT_MAX) groups.set(RECENT, new ArrayList<>(recent.subList(0, RECENT_MAX)));

            ArrayList<BaseAllAppsAdapter$AdapterItem> items = new ArrayList<>();
            ArrayList<AlphabeticalAppsList$FastScrollSectionInfo> sections = new ArrayList<>();
            Integer open = sOpen.get(list);
            if (open != null && groups.get(open).isEmpty()) {
                sOpen.remove(list);
                open = null;
            }
            if (open == null) {
                items.add(new Switch(mode));
                position++;
            }
            if (open == null && mode == MODE_ALPHABETICAL) {
                // As addAppsWithSections, but after the switch.
                String section = null;
                for (Object o : apps) {
                    AppInfo app = (AppInfo) o;
                    items.add(BaseAllAppsAdapter$AdapterItem.asApp(app));
                    if (app.sectionName != null && !app.sectionName.equals(section)) {
                        section = app.sectionName;
                        sections.add(new AlphabeticalAppsList$FastScrollSectionInfo(section, position));
                    }
                    position++;
                }
            } else if (open != null || mode == MODE_CARDS) {
                // One category opened, or every category as a card of icons.
                for (int category = 0; category < COUNT; category++) {
                    int c = open != null ? open : category == 0 ? RECENT : ORDER[category - 1];
                    List<AppInfo> group = groups.get(c);
                    // The cards, as before the tiles, leave Recently added to the tiles.
                    if (group.isEmpty() || (open == null && c == RECENT)) continue;
                    items.add(new Title(c, open != null ? "‹  " + title(c) : title(c), open != null));
                    sections.add(new AlphabeticalAppsList$FastScrollSectionInfo(shortTitle(c), position));
                    position++;
                    for (AppInfo app : group) {
                        items.add(BaseAllAppsAdapter$AdapterItem.asApp(app));
                        position++;
                    }
                    if (open != null) break;
                }
            } else {
                ArrayList<Integer> tiles = new ArrayList<>();
                if (!groups.get(RECENT).isEmpty()) tiles.add(RECENT);
                for (int c : ORDER) {
                    if (!groups.get(c).isEmpty()) tiles.add(c);
                }
                int columns = Math.max(2, list.mNumAppsPerRowAllApps / 2);
                for (int i = 0; i < tiles.size(); i += columns) {
                    int n = Math.min(columns, tiles.size() - i);
                    int[] categories = new int[n];
                    ArrayList<List<AppInfo>> rowApps = new ArrayList<>();
                    for (int j = 0; j < n; j++) {
                        categories[j] = tiles.get(i + j);
                        rowApps.add(groups.get(categories[j]));
                    }
                    items.add(new TileRow(columns, categories, rowApps));
                    sections.add(new AlphabeticalAppsList$FastScrollSectionInfo(shortTitle(categories[0]), position));
                    position++;
                }
            }
            list.mAdapterItems.addAll(items);
            list.mFastScrollerSections.addAll(sections);
            return position;
        } catch (Throwable t) {
            Log.e(TAG, "addApps", t);
            return -1;
        }
    }

    private static android.content.SharedPreferences prefs(Context context) {
        // Device-protected: the launcher runs before the user unlocks.
        return context.createDeviceProtectedStorageContext().getSharedPreferences("pc_app_library",
                Context.MODE_PRIVATE);
    }

    private static int mode(Context context) {
        int mode = Settings.Global.getInt(context.getContentResolver(), "pc_app_library", MODE_CARDS);
        try {
            mode = prefs(context).getInt("mode", mode);
        } catch (Exception e) {
            Log.w(TAG, "mode", e);
        }
        return mode == MODE_ALPHABETICAL || mode == MODE_TILES ? mode : MODE_CARDS;
    }

    /** Switches every list to a view. */
    static void setMode(View from, int mode) {
        try {
            prefs(from.getContext()).edit().putInt("mode", mode).apply();
        } catch (Exception e) {
            Log.w(TAG, "setMode", e);
        }
        sOpen.clear();
        for (AlphabeticalAppsList list : new ArrayList<>(sLists.keySet())) list.onAppsUpdated();
        scrollToTop(from);
    }

    private static void scrollToTop(View from) {
        for (ViewParent p = from.getParent(); p != null; p = p.getParent()) {
            if (p instanceof RecyclerView) {
                ((RecyclerView) p).scrollToPosition(0);
                break;
            }
        }
    }

    /** {category, 1 if a system app, first install time}. */
    private static long[] describe(Context context, AppInfo app) {
        String pkg = app.componentName == null ? "" : app.componentName.getPackageName();
        long[] cached = sPackages.get(pkg);
        if (cached != null) return cached;
        ApplicationInfo info = null;
        try {
            info = context.getSystemService(LauncherApps.class).getApplicationInfo(pkg, 0, app.user);
        } catch (Exception e) {
            // keep the package name's guess
        }
        long installed = 0;
        try {
            installed = context.getPackageManager().getPackageInfo(pkg, 0).firstInstallTime;
        } catch (Exception e) {
            // not in Recently added
        }
        boolean system = info != null && (info.flags & ApplicationInfo.FLAG_SYSTEM) != 0;
        int category;
        Integer known = KNOWN.get(pkg);
        if (known != null) {
            category = known;
        } else if (info != null && declared(info.category) >= 0) {
            category = declared(info.category);
        } else if (info != null && (info.flags & ApplicationInfo.FLAG_IS_GAME) != 0) {
            category = GAMES;
        } else {
            category = -1;
            String p = pkg.toLowerCase(Locale.ROOT);
            for (int k = 0; k < KEYWORDS.length && category < 0; k++) {
                for (String word : KEYWORDS[k]) {
                    if (p.contains(word)) {
                        category = KEYWORD_CATEGORY[k];
                        break;
                    }
                }
            }
            if (category < 0) category = system ? UTILITIES : OTHER;
        }
        Log.i(TAG, pkg + " (declared " + (info == null ? "?" : info.category) + ") -> " + TITLE_EN[category]);
        long[] p = {category, system ? 1 : 0, installed};
        sPackages.put(pkg, p);
        return p;
    }

    private static int declared(int category) {
        switch (category) {
            case ApplicationInfo.CATEGORY_GAME: return GAMES;
            case ApplicationInfo.CATEGORY_AUDIO: return AUDIO;
            case ApplicationInfo.CATEGORY_VIDEO: return VIDEO;
            case ApplicationInfo.CATEGORY_IMAGE: return IMAGES;
            case ApplicationInfo.CATEGORY_SOCIAL: return SOCIAL;
            case ApplicationInfo.CATEGORY_NEWS: return NEWS;
            case ApplicationInfo.CATEGORY_MAPS: return MAPS;
            case ApplicationInfo.CATEGORY_PRODUCTIVITY: return PRODUCTIVITY;
            case ApplicationInfo.CATEGORY_ACCESSIBILITY: return ACCESSIBILITY;
            default: return -1;
        }
    }

    /** Opens a category in place of the tiles, or closes it (category -1). */
    static void open(BaseAllAppsAdapter adapter, View from, int category) {
        AlphabeticalAppsList list = adapter.mApps;
        if (category < 0) {
            if (sOpen.remove(list) == null) return;
        } else {
            sOpen.put(list, category);
        }
        list.onAppsUpdated();
        scrollToTop(from);
    }

    /** Closes an opened category when the apps go away (the taskbar's apps are a window of their own). */
    private static void watch(final BaseAllAppsAdapter adapter, ViewGroup parent) {
        if (!(parent instanceof RecyclerView) || sWatched.containsKey(parent)) return;
        sWatched.put((RecyclerView) parent, Boolean.TRUE);
        parent.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override
            public void onViewAttachedToWindow(View v) {}

            @Override
            public void onViewDetachedFromWindow(View v) {
                if (sOpen.remove(adapter.mApps) != null) adapter.mApps.onAppsUpdated();
            }
        });
    }

    private static int textColor(Context context) {
        TypedArray a = context.obtainStyledAttributes(new int[] {android.R.attr.textColorPrimary});
        int color = a.getColor(0, 0xffffffff);
        a.recycle();
        return color;
    }

    private static int fillColor(Context context) {
        int fill = 0x1fffffff;
        int attr = context.getResources().getIdentifier("groupHighlight", "attr", context.getPackageName());
        if (attr != 0) {
            TypedArray a = context.obtainStyledAttributes(new int[] {attr});
            fill = a.getColor(0, fill);
            a.recycle();
        }
        return fill;
    }

    /** The view of a title or of a row of tiles, or null for the adapter's own types. */
    public static BaseAllAppsAdapter$ViewHolder createHolder(BaseAllAppsAdapter adapter, ViewGroup parent,
            int viewType) {
        if (viewType == VIEW_TYPE_SWITCH) {
            SwitchView view = new SwitchView(parent.getContext());
            view.setLayoutParams(new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT));
            return new BaseAllAppsAdapter$ViewHolder(view);
        }
        if (viewType == VIEW_TYPE_TILES) {
            TileRowView row = new TileRowView(parent.getContext(), adapter);
            row.setLayoutParams(new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT));
            watch(adapter, parent);
            return new BaseAllAppsAdapter$ViewHolder(row);
        }
        if (viewType != VIEW_TYPE_TITLE) return null;
        Context context = parent.getContext();
        float dp = context.getResources().getDisplayMetrics().density;
        TextView title = new TextView(context);
        title.setSingleLine(true);
        title.setEllipsize(TextUtils.TruncateAt.END);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        title.setTypeface(Typeface.create(Typeface.DEFAULT, 600, false));
        title.setTextColor(textColor(context));
        title.setPadding(Math.round(20 * dp), Math.round((Cards.GAP_DP + 14) * dp), Math.round(20 * dp),
                Math.round(2 * dp));
        title.setLayoutParams(new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));
        if (parent instanceof RecyclerView) Cards.addTo((RecyclerView) parent);
        watch(adapter, parent);
        return new BaseAllAppsAdapter$ViewHolder(title);
    }

    /** Binds a title or a row of tiles: false for the adapter's own types. */
    public static boolean bindHolder(final BaseAllAppsAdapter adapter, BaseAllAppsAdapter$ViewHolder holder,
            int position) {
        int type = holder.getItemViewType();
        if (type != VIEW_TYPE_TITLE && type != VIEW_TYPE_TILES && type != VIEW_TYPE_SWITCH) return false;
        List items = adapter.mApps.getAdapterItems();
        Object item = position >= 0 && position < items.size() ? items.get(position) : null;
        if (item instanceof Switch) {
            ((SwitchView) holder.itemView).bind(((Switch) item).mode);
        } else if (item instanceof TileRow) {
            ((TileRowView) holder.itemView).bind((TileRow) item);
        } else if (item instanceof Title) {
            Title title = (Title) item;
            ((TextView) holder.itemView).setText(title.title);
            if (title.opened) {
                holder.itemView.setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        open(adapter, v, -1);
                    }
                });
            } else {
                holder.itemView.setOnClickListener(null);
                holder.itemView.setClickable(false);
            }
        }
        holder.itemView.setVisibility(View.VISIBLE);
        return true;
    }

    /** A segmented switch, as iOS draws one: Categories, Tiles, A–Z. */
    static final class SwitchView extends LinearLayout {
        private final TextView[] mSegments = new TextView[MODES.length];
        private final GradientDrawable[] mSelected = new GradientDrawable[MODES.length];

        SwitchView(Context context) {
            super(context);
            float dp = context.getResources().getDisplayMetrics().density;
            setGravity(Gravity.CENTER_HORIZONTAL);
            setPadding(0, Math.round(12 * dp), 0, Math.round(2 * dp));
            LinearLayout group = new LinearLayout(context);
            GradientDrawable background = new GradientDrawable();
            background.setColor(fillColor(context));
            background.setCornerRadius(10 * dp);
            group.setBackground(background);
            int pad = Math.round(2 * dp);
            group.setPadding(pad, pad, pad, pad);
            int color = textColor(context);
            String[] labels = italian() ? MODE_IT : MODE_EN;
            for (int i = 0; i < MODES.length; i++) {
                final int mode = MODES[i];
                TextView segment = new TextView(context);
                segment.setText(labels[i]);
                segment.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
                segment.setTextColor(color);
                segment.setGravity(Gravity.CENTER);
                segment.setMinWidth(Math.round(84 * dp));
                segment.setPadding(Math.round(14 * dp), Math.round(5 * dp), Math.round(14 * dp),
                        Math.round(5 * dp));
                segment.setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        setMode(SwitchView.this, mode);
                    }
                });
                mSelected[i] = new GradientDrawable();
                mSelected[i].setColor((color & 0x00ffffff) | 0x30000000);
                mSelected[i].setCornerRadius(8 * dp);
                mSegments[i] = segment;
                group.addView(segment);
            }
            addView(group, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT,
                    ViewGroup.LayoutParams.WRAP_CONTENT));
        }

        void bind(int mode) {
            for (int i = 0; i < MODES.length; i++) {
                boolean selected = MODES[i] == mode;
                mSegments[i].setBackground(selected ? mSelected[i] : null);
                mSegments[i].setTypeface(Typeface.create(Typeface.DEFAULT, selected ? 600 : 400, false));
                mSegments[i].setSelected(selected);
            }
        }
    }

    /** A row of tiles, each as wide as two columns of icons. */
    static final class TileRowView extends ViewGroup {
        private final BaseAllAppsAdapter mAdapter;
        private final ArrayList<TileView> mTiles = new ArrayList<>();
        private int mColumns = 3;

        TileRowView(Context context, BaseAllAppsAdapter adapter) {
            super(context);
            mAdapter = adapter;
        }

        void bind(TileRow row) {
            mColumns = row.columns;
            while (mTiles.size() < mColumns) {
                TileView tile = new TileView(getContext(), mAdapter);
                mTiles.add(tile);
                addView(tile);
            }
            for (int i = 0; i < mTiles.size(); i++) {
                TileView tile = mTiles.get(i);
                if (i < row.categories.length) {
                    tile.setVisibility(VISIBLE);
                    tile.bind(row.categories[i], row.apps.get(i));
                } else {
                    tile.setVisibility(i < mColumns ? INVISIBLE : GONE);
                }
            }
            requestLayout();
        }

        @Override
        protected void onMeasure(int widthSpec, int heightSpec) {
            int width = MeasureSpec.getSize(widthSpec);
            int slot = width / mColumns;
            int height = 0;
            for (TileView tile : mTiles) {
                if (tile.getVisibility() == GONE) continue;
                tile.measure(MeasureSpec.makeMeasureSpec(slot, MeasureSpec.EXACTLY),
                        MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
                height = Math.max(height, tile.getMeasuredHeight());
            }
            setMeasuredDimension(width, height);
        }

        @Override
        protected void onLayout(boolean changed, int l, int t, int r, int b) {
            int slot = (r - l) / mColumns;
            for (int i = 0; i < mTiles.size(); i++) {
                TileView tile = mTiles.get(i);
                if (tile.getVisibility() == GONE) continue;
                tile.layout(i * slot, 0, i * slot + tile.getMeasuredWidth(), tile.getMeasuredHeight());
            }
        }
    }

    /**
     * A category's tile: up to four apps in a rounded square, three when a cluster of four more stands in for
     * the rest, the category's name under it. The apps are the launcher's own icons, so a tap opens the app
     * and a long press drags it; the cluster, the square and the name open the category.
     */
    static final class TileView extends ViewGroup implements View.OnClickListener {
        private final BaseAllAppsAdapter mAdapter;
        private final BubbleTextView[] mIcons = new BubbleTextView[4];
        private final ClusterView mCluster;
        private final TextView mLabel;
        private final Paint mPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF mSquare = new RectF();
        private final float mDp;
        private final int mIconSize;
        private int mCategory = -1;

        TileView(Context context, BaseAllAppsAdapter adapter) {
            super(context);
            mAdapter = adapter;
            mDp = context.getResources().getDisplayMetrics().density;
            setWillNotDraw(false);
            mPaint.setColor(fillColor(context));
            for (int i = 0; i < mIcons.length; i++) {
                mIcons[i] = adapter.getIconOnCreateSetup(this);
                mIcons[i].setCenterVertically(false);
                addView(mIcons[i]);
            }
            mIconSize = mIcons[0].getIconSize();
            mCluster = new ClusterView(context);
            mCluster.setOnClickListener(this);
            addView(mCluster);
            mLabel = new TextView(context);
            mLabel.setSingleLine(true);
            mLabel.setEllipsize(TextUtils.TruncateAt.END);
            mLabel.setGravity(Gravity.CENTER_HORIZONTAL);
            mLabel.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
            mLabel.setTypeface(Typeface.create(Typeface.DEFAULT, 500, false));
            mLabel.setTextColor(textColor(context));
            mLabel.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            addView(mLabel);
            setOnClickListener(this);
        }

        void bind(int category, List<AppInfo> apps) {
            mCategory = category;
            String name = title(category);
            mLabel.setText(name);
            setContentDescription(name);
            mCluster.setContentDescription(name);
            boolean cluster = apps.size() > 4;
            int big = cluster ? 3 : Math.min(4, apps.size());
            for (int i = 0; i < mIcons.length; i++) {
                BubbleTextView icon = mIcons[i];
                if (i < big) {
                    icon.setVisibility(VISIBLE);
                    icon.reset();
                    icon.applyFromApplicationInfo(apps.get(i));
                    icon.setContainerTextVisibility(false);
                } else {
                    icon.setVisibility(GONE);
                }
            }
            mCluster.setVisibility(cluster ? VISIBLE : GONE);
            if (cluster) mCluster.setApps(apps.subList(3, Math.min(7, apps.size())));
        }

        @Override
        public void onClick(View v) {
            if (mCategory >= 0) open(mAdapter, this, mCategory);
        }

        private int square(int slot) {
            return Math.round(Math.min(slot - 2 * Math.max(8 * mDp, slot * 0.07f), mIconSize * 4.6f));
        }

        @Override
        protected void onMeasure(int widthSpec, int heightSpec) {
            int slot = MeasureSpec.getSize(widthSpec);
            int s = square(slot);
            int q = Math.round((s - 2 * s * 0.08f) / 2);
            int iconSize = Math.round(Math.min(q * 0.84f, mIconSize * 1.6f));
            int exact = MeasureSpec.makeMeasureSpec(q, MeasureSpec.EXACTLY);
            for (BubbleTextView icon : mIcons) {
                icon.setIconSize(iconSize);
                icon.setPadding(0, (q - iconSize) / 2, 0, 0);
                icon.measure(exact, exact);
            }
            mCluster.measure(exact, exact);
            mLabel.measure(MeasureSpec.makeMeasureSpec(slot, MeasureSpec.EXACTLY),
                    MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
            int height = Math.round(12 * mDp) + s + Math.round(6 * mDp) + mLabel.getMeasuredHeight()
                    + Math.round(6 * mDp);
            setMeasuredDimension(slot, height);
        }

        @Override
        protected void onLayout(boolean changed, int l, int t, int r, int b) {
            int slot = r - l;
            int s = square(slot);
            int left = (slot - s) / 2;
            int top = Math.round(12 * mDp);
            mSquare.set(left, top, left + s, top + s);
            int pad = Math.round(s * 0.08f);
            int q = mCluster.getMeasuredWidth();
            for (int i = 0; i < 4; i++) {
                View child = i < 3 || mIcons[3].getVisibility() != GONE ? mIcons[i] : mCluster;
                int x = left + pad + (i % 2) * q;
                int y = top + pad + (i / 2) * q;
                child.layout(x, y, x + q, y + q);
            }
            if (mIcons[3].getVisibility() != GONE) mCluster.layout(0, 0, 0, 0);
            int y = top + s + Math.round(6 * mDp);
            mLabel.layout(0, y, slot, y + mLabel.getMeasuredHeight());
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float radius = mSquare.width() * 0.2f;
            canvas.drawRoundRect(mSquare, radius, radius, mPaint);
        }
    }

    /** Four small icons that stand in for the rest of a category. */
    static final class ClusterView extends View {
        private final ArrayList<Drawable> mIcons = new ArrayList<>();

        ClusterView(Context context) {
            super(context);
        }

        void setApps(List<AppInfo> apps) {
            mIcons.clear();
            for (AppInfo app : apps) {
                if (app.bitmap != null) mIcons.add(app.bitmap.newIcon(getContext()));
            }
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth(), h = getHeight();
            int size = Math.round(Math.min(w, h) * 0.3f);
            int gap = Math.round(Math.min(w, h) * 0.07f);
            int x0 = Math.round((w - 2 * size - gap) / 2), y0 = Math.round((h - 2 * size - gap) / 2);
            for (int i = 0; i < mIcons.size() && i < 4; i++) {
                int x = x0 + (i % 2) * (size + gap), y = y0 + (i / 2) * (size + gap);
                Drawable d = mIcons.get(i);
                d.setBounds(x, y, x + size, y + size);
                d.draw(canvas);
            }
        }
    }

    /** Draws a rounded card behind each title and its apps. */
    static final class Cards extends RecyclerView$ItemDecoration {
        static final int GAP_DP = 20;
        private static final WeakHashMap<RecyclerView, Boolean> sPending = new WeakHashMap<>();
        private final Paint mPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float mRadius, mGap, mBottom;

        Cards(Context context) {
            float dp = context.getResources().getDisplayMetrics().density;
            mRadius = 24 * dp;
            mGap = GAP_DP * dp;
            mBottom = 8 * dp;
            mPaint.setColor(fillColor(context));
        }

        /** Adds the cards to rv after the layout in progress: RecyclerView refuses a decoration during one. */
        static void addTo(final RecyclerView rv) {
            if (has(rv) || sPending.containsKey(rv)) return;
            sPending.put(rv, Boolean.TRUE);
            rv.post(new Runnable() {
                @Override
                public void run() {
                    if (rv.isComputingLayout()) {
                        rv.post(this);
                        return;
                    }
                    sPending.remove(rv);
                    if (!has(rv)) rv.addItemDecoration(new Cards(rv.getContext()));
                }
            });
        }

        private static boolean has(RecyclerView rv) {
            for (int i = 0; i < rv.getItemDecorationCount(); i++) {
                if (rv.getItemDecorationAt(i) instanceof Cards) return true;
            }
            return false;
        }

        @Override
        public void onDraw(Canvas canvas, RecyclerView rv, RecyclerView$State state) {
            if (!(rv.getAdapter() instanceof BaseAllAppsAdapter)) return;
            List items = ((BaseAllAppsAdapter) rv.getAdapter()).mApps.getAdapterItems();
            // Per card, by its title's position: top, bottom, title seen, last app seen.
            HashMap<Integer, float[]> cards = new HashMap<>();
            for (int i = 0; i < rv.getChildCount(); i++) {
                View child = rv.getChildAt(i);
                int pos = rv.getChildAdapterPosition(child);
                if (pos < 0 || pos >= items.size()) continue;
                int start = pos;
                while (start >= 0 && !(items.get(start) instanceof Title)) {
                    if (!BaseAllAppsAdapter.isIconViewType(((BaseAllAppsAdapter$AdapterItem) items.get(start)).viewType)) {
                        start = -1;
                        break;
                    }
                    start--;
                }
                if (start < 0) continue;
                float top = child.getY() + (pos == start ? mGap : 0);
                float bottom = child.getY() + child.getHeight() * child.getScaleY();
                boolean last = pos + 1 >= items.size() || !BaseAllAppsAdapter.isIconViewType(
                        ((BaseAllAppsAdapter$AdapterItem) items.get(pos + 1)).viewType);
                float[] card = cards.get(start);
                if (card == null) {
                    card = new float[] {top, bottom, 0, 0};
                    cards.put(start, card);
                }
                card[0] = Math.min(card[0], top);
                card[1] = Math.max(card[1], bottom);
                if (pos == start) card[2] = 1;
                if (last) card[3] = 1;
            }
            float left = rv.getPaddingLeft();
            float right = rv.getWidth() - rv.getPaddingRight();
            for (float[] card : cards.values()) {
                float top = card[2] != 0 ? card[0] : Math.min(card[0], -mRadius);
                float bottom = card[3] != 0 ? card[1] + mBottom : Math.max(card[1], rv.getHeight() + mRadius);
                canvas.drawRoundRect(left, top, right, bottom, mRadius, mRadius, mPaint);
            }
        }
    }
}
