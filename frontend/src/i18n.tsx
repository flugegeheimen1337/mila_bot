import { createContext, useContext, useEffect, useMemo, useState } from "react";

export type Lang = "ru" | "en";

const copy = {
  ru: {
    home: "Главная",
    catalog: "Каталог",
    library: "Библиотека",
    profile: "Профиль",
    packages: "Пакеты",
    menu: "Меню",
    packageCases: "Пакеты разборов",
    support: "Поддержка",
    notifications: "Уведомления",
    welcome: "Добро пожаловать",
    welcomeTo: "в",
    searchMaterials: "Поиск по материалам",
    balance: "Баланс",
    balanceHint: "Доступно для открытия материалов",
    pickCase: "Чтобы выбрать кейс, перейдите в каталог",
    packageActive: "Пакет активен",
    until: "до",
    popular: "Популярные темы",
    seeAll: "Смотреть все",
    searchCatalog: "Поиск по каталогу",
    allTopics: "Все темы",
    nothingFound: "Ничего не найдено. Попробуйте другое слово или категорию.",
    inLibrary: "Уже в библиотеке",
    choosePackage: "Выберите пакет разборов",
    packageLede: "Откройте нужные материалы и получайте экспертные знания в удобном формате. Пакет не продлевается автоматически.",
    accessFor: "Доступ на",
    recommended: "Рекомендуем",
    payMethod: "Способ оплаты",
    payUnavailable: "Оплата временно недоступна.",
    payCard: "Карта Visa / Mastercard",
    paySbp: "СБП",
    payMock: "Тестовая оплата",
    payForeign: "Зарубежная карта",
    payApple: "Apple Pay",
    payGoogle: "Google Pay",
    payhotNote: "Сумма пересчитана в евро по курсу ЦБ. Итоговую сумму страница PayHot покажет до списания.",
    emailReceipt: "Email для чека",
    emailHint: "Магазин отправляет чек на эту почту. Без неё оплата не создаётся.",
    mockNote: "Тестовая оплата доступна только в среде разработки и не списывает деньги.",
    pay: "Оплатить",
    creatingInvoice: "Создаём счёт...",
    payPending: "Если оплата прошла, баланс обновится в течение нескольких секунд.",
    invoiceNoLink: "Счёт создан, но ссылка на оплату не получена.",
    orderFailed: "Не удалось создать заказ",
    payDown: "Оплата сейчас недоступна",
    mirNote: "На странице ЮKassa также принимается карта «Мир».",
    myLibrary: "Моя библиотека",
    libraryLede: "Открытые материалы остаются здесь и после окончания пакета.",
    searchLibrary: "Поиск по библиотеке",
    libraryEmpty: "Пока пусто. Откройте первый материал в каталоге.",
    professional: "Профессиональный аккаунт",
    orders: "История покупок",
    packageTerms: "Срок действия пакетов",
    favorites: "Избранное",
    accountSettings: "Настройки аккаунта",
    help: "Помощь и поддержка",
    of: "из",
    noPackages: "Активных пакетов нет.",
    supportMissing: "Контакт поддержки появится здесь после настройки.",
    write: "Написать",
    noOrders: "Покупок пока нет.",
    favoritesEmpty: "Отмечайте материалы, чтобы вернуться к ним.",
    settings: "Настройки",
    notifyExpiry: "Напоминания о сроке пакета",
    notifyNew: "Новые материалы",
    notifyBurn: "Сообщение о сгорании остатка",
    notifyPay: "Сообщение об оплате отправляется всегда: это служебное уведомление.",
    lightTheme: "Светлая тема",
    darkTheme: "Тёмная тема",
    logout: "Выйти",
    login: "Вход",
    loginLede: "Один аккаунт для сайта и Telegram Mini App. Браузер подтверждает вход через бота.",
    openTelegram: "Открыть Telegram",
    preparingLogin: "Готовим вход...",
    openBot: "Откройте бота и нажмите «Запустить». Эта страница войдёт сама.",
    loginCheckFailed: "Не удалось проверить вход",
    loginStartFailed: "Не удалось начать вход",
    demo: "Демо-вход",
    materialUnavailable: "Материал недоступен.",
    materialOpen: "Материал открыт",
    about: "Описание",
    aboutMaterial: "О материале",
    openForOne: "Открыть за 1 разбор",
    inside: "Внутри: текст разбора и",
    photos: "фото",
    removeFavorite: "Убрать из избранного",
    addFavorite: "В избранное",
    openFailed: "Не удалось открыть материал",
    openQuestion: "Открыть материал?",
    spend: "Спишется 1 разбор. Останется",
    reopenFree: "Повторное открытие бесплатное.",
    opening: "Открываем...",
    confirm: "Подтвердить",
    cancel: "Отмена",
    buyPackage: "Купить пакет",
    close: "Закрыть",
    document: "Документ",
    legalOriginal: "Текст документа опубликован на русском языке.",
    cardOriginal: "Текст этой карточки опубликован на русском языке.",
    mockPay: "Тестовая оплата",
    mockLede: "Это локальный провайдер. Деньги не списываются. В production этот экран недоступен.",
    checking: "Проверяем...",
    confirmMock: "Подтвердить тестовую оплату",
    credited: "Пакет начислен.",
    homeLink: "На главную",
    error: "Ошибка",
    checkingPay: "Проверяем оплату",
    checkingLede: "Статус берётся у ЮKassa, а не из адреса страницы.",
    checkStatus: "Статус проверки",
    order: "Заказ",
    toPackages: "К пакетам",
    subtitle: "Экспертная база знаний для специалистов в области трихологии и эстетической медицины",
  },
  en: {
    home: "Home",
    catalog: "Catalog",
    library: "Library",
    profile: "Profile",
    packages: "Packages",
    menu: "Menu",
    packageCases: "Case packages",
    support: "Support",
    notifications: "Notifications",
    welcome: "Welcome",
    welcomeTo: "to",
    searchMaterials: "Search materials",
    balance: "Balance",
    balanceHint: "Available to open materials",
    pickCase: "To choose a case, open the catalog",
    packageActive: "Package is active",
    until: "until",
    popular: "Popular topics",
    seeAll: "See all",
    searchCatalog: "Search the catalog",
    allTopics: "All topics",
    nothingFound: "Nothing found. Try another word or category.",
    inLibrary: "Already in your library",
    choosePackage: "Choose a package",
    packageLede: "Open the materials you need. A package is a one-time purchase and does not renew.",
    accessFor: "Access for",
    recommended: "Recommended",
    payMethod: "Payment method",
    payUnavailable: "Payment is temporarily unavailable.",
    payCard: "Visa / Mastercard",
    paySbp: "SBP",
    payMock: "Test payment",
    payForeign: "Foreign card",
    payApple: "Apple Pay",
    payGoogle: "Google Pay",
    payhotNote: "The amount is converted to euros at the Bank of Russia rate. The PayHot page shows the final amount before the charge.",
    emailReceipt: "Email for the receipt",
    emailHint: "The receipt is sent to this address. Payment cannot start without it.",
    mockNote: "Test payment is available only in development and does not charge money.",
    pay: "Pay",
    creatingInvoice: "Creating the invoice...",
    payPending: "If the payment succeeded, the balance updates within a few seconds.",
    invoiceNoLink: "The invoice was created, but the payment link did not arrive.",
    orderFailed: "Could not create the order",
    payDown: "Payment is unavailable right now",
    mirNote: "Mir cards are also accepted on the YooKassa page.",
    myLibrary: "My library",
    libraryLede: "Opened materials stay here after the package expires.",
    searchLibrary: "Search the library",
    libraryEmpty: "Nothing here yet. Open the first material in the catalog.",
    professional: "Professional account",
    orders: "Purchase history",
    packageTerms: "Package expiry",
    favorites: "Favorites",
    accountSettings: "Account settings",
    help: "Help and support",
    of: "of",
    noPackages: "No active packages.",
    supportMissing: "A support contact will appear here once it is set.",
    write: "Write",
    noOrders: "No purchases yet.",
    favoritesEmpty: "Save materials to come back to them.",
    settings: "Settings",
    notifyExpiry: "Package expiry reminders",
    notifyNew: "New materials",
    notifyBurn: "Notice when unused credits expire",
    notifyPay: "A payment message is always sent. It is a service notice.",
    lightTheme: "Light theme",
    darkTheme: "Dark theme",
    logout: "Log out",
    login: "Sign in",
    loginLede: "One account for the site and the Telegram Mini App. The browser confirms sign-in through the bot.",
    openTelegram: "Open Telegram",
    preparingLogin: "Preparing sign-in...",
    openBot: "Open the bot and press Start. This page will sign in on its own.",
    loginCheckFailed: "Could not check sign-in",
    loginStartFailed: "Could not start sign-in",
    demo: "Demo sign-in",
    materialUnavailable: "This material is unavailable.",
    materialOpen: "Material opened",
    about: "Overview",
    aboutMaterial: "About this material",
    openForOne: "Open for 1 case",
    inside: "Inside: the case text and",
    photos: "photos",
    removeFavorite: "Remove from favorites",
    addFavorite: "Save",
    openFailed: "Could not open the material",
    openQuestion: "Open this material?",
    spend: "This uses 1 case. Remaining:",
    reopenFree: "Opening it again is free.",
    opening: "Opening...",
    confirm: "Confirm",
    cancel: "Cancel",
    buyPackage: "Buy a package",
    close: "Close",
    document: "Document",
    legalOriginal: "The document text is published in Russian.",
    cardOriginal: "This card is published in Russian.",
    mockPay: "Test payment",
    mockLede: "This is a local provider. No money is charged. This screen is unavailable in production.",
    checking: "Checking...",
    confirmMock: "Confirm the test payment",
    credited: "The package has been added.",
    homeLink: "Home",
    error: "Error",
    checkingPay: "Checking the payment",
    checkingLede: "The status comes from YooKassa, not from the page address.",
    checkStatus: "Check status",
    order: "Order",
    toPackages: "To packages",
    subtitle: "A knowledge base for SMP artists and trichologists",
  },
} as const;

type Copy = (typeof copy)["ru"];

export function documentTitle(title: string, lang: Lang): string {
  if (lang === "ru") return title;
  if (title.startsWith("Политика")) return "Privacy policy";
  if (title.startsWith("Публичная")) return "Public offer";
  if (title.startsWith("Согласие")) return "Consent to data processing";
  return title;
}

const I18nContext = createContext<{ lang: Lang; setLang: (lang: Lang) => void; t: Copy } | null>(null);

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem("baav_lang") === "en" ? "en" : "ru"));
  const setLang = (next: Lang) => {
    localStorage.setItem("baav_lang", next);
    setLangState(next);
  };
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  const value = useMemo(() => ({ lang, setLang, t: copy[lang] as Copy }), [lang]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n() {
  const value = useContext(I18nContext);
  if (!value) throw new Error("i18n");
  return value;
}

export function LanguageButton({ onDark = false }: { onDark?: boolean }) {
  const { lang, setLang } = useI18n();
  const next: Lang = lang === "ru" ? "en" : "ru";
  return (
    <button
      type="button"
      className={onDark ? "lang-switch" : "lang-switch light"}
      onClick={() => setLang(next)}
      aria-label={next === "en" ? "English" : "Русский"}
    >
      {next.toUpperCase()}
    </button>
  );
}

export const i18nCopy = copy;
