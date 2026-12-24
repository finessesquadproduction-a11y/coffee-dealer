<?php
// Приём заявок с формы: письмо и (если настроен) Telegram.
// Настройки лежат в файле coffeedealer-config.php на уровень ВЫШЕ папки сайта,
// чтобы их нельзя было открыть из браузера. Образец: config.example.php.
declare(strict_types=1);

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function answer(int $code, bool $ok): void
{
    http_response_code($code);
    echo json_encode(['ok' => $ok]);
    exit;
}

if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
    answer(405, false);
}

$in = json_decode((string) file_get_contents('php://input', false, null, 0, 10000), true);
if (!is_array($in)) {
    answer(400, false);
}
// Скрытое поле заполняют только боты: отвечаем «ок», но ничего не отправляем.
if (!empty($in['website'])) {
    answer(200, true);
}

function field(array $in, string $key, int $max): string
{
    $v = is_string($in[$key] ?? null) ? $in[$key] : '';
    $v = preg_replace('/[\x00-\x09\x0B-\x1F\x7F]/u', ' ', $v) ?? '';
    return trim(mb_substr($v, 0, $max));
}

$name = field($in, 'name', 100);
$contact = field($in, 'contact', 100);
$way = field($in, 'way', 20);
$date = field($in, 'date', 10);
$comment = field($in, 'comment', 200);

$titles = ['Кофе', 'Коктейли', 'Лимонады', 'Zero proof', 'Милкшейки'];
$prices = [400, 700, 400, 700, 700];
$counts = is_array($in['counts'] ?? null) ? array_values($in['counts']) : [];
$lines = [];
$sum = 0;
$huge = false;
$total = 0;
foreach ($titles as $i => $title) {
    $n = is_int($counts[$i] ?? null) ? max(0, min(1100, $counts[$i])) : 0;
    $total += $n;
    if ($n > 1000) {
        $huge = true;
        $lines[] = "$title: больше 1000";
    } elseif ($n > 0) {
        $sum += $n * $prices[$i];
        $lines[] = "$title: $n";
    }
}

if ($name === '' || $contact === '' || $total < 100
    || !in_array($way, ['Instagram', 'Telegram', 'WhatsApp', 'Max'], true)
    || ($date !== '' && !preg_match('/^\d{4}-\d{2}-\d{2}$/', $date))) {
    answer(422, false);
}

$text = "Новая заявка с coffeedealer.bar\n\n"
    . "Имя: $name\n"
    . "Связь: $way, $contact\n"
    . 'Дата: ' . ($date === '' ? 'пока неизвестна' : implode('.', array_reverse(explode('-', $date)))) . "\n\n"
    . implode("\n", $lines) . "\n"
    . 'Сумма: ' . ($huge ? 'обсудить лично' : number_format(max(40000, $sum), 0, '', ' ') . ' ₽') . "\n"
    . ($comment === '' ? '' : "\nКомментарий: $comment\n");

$configFile = dirname(__DIR__) . '/coffeedealer-config.php';
$config = is_file($configFile) ? require $configFile : [];
$sent = false;

if (!empty($config['mail_to'])) {
    $sent = mail(
        $config['mail_to'],
        '=?UTF-8?B?' . base64_encode('Новая заявка, Кофе Дилер') . '?=',
        $text,
        "From: noreply@coffeedealer.bar\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: 8bit"
    );
}

if (!empty($config['telegram_token']) && !empty($config['telegram_chat'])) {
    $ch = curl_init('https://api.telegram.org/bot' . $config['telegram_token'] . '/sendMessage');
    curl_setopt_array($ch, [
        CURLOPT_POSTFIELDS => ['chat_id' => $config['telegram_chat'], 'text' => $text],
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 4,
        CURLOPT_TIMEOUT => 8,
    ]);
    curl_exec($ch);
    $sent = curl_getinfo($ch, CURLINFO_HTTP_CODE) === 200 || $sent;
}

answer($sent ? 200 : 502, $sent);
