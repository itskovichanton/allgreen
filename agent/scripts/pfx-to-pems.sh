#!/bin/sh

# Имена файлов
PFX_FILE="certificate.pfx"
CERT_OUT="client-cert.pem"
KEY_OUT="client-key.pem"

# Проверка наличия исходного файла
if [ ! -f "$PFX_FILE" ]; then
    echo "Ошибка: Файл $PFX_FILE не найден в текущей директории!"
    exit 1
fi

# Запрос пароля от PFX
echo -n "Введите пароль от PFX-файла: "
stty -echo
read -r PASSWORD
stty echo
echo ""

# Извлечение сертификата
echo "Экспорт сертификата..."
if openssl pkcs12 -in "$PFX_FILE" -clcerts -nokeys -out "$CERT_OUT" -password pass:"$PASSWORD" 2>/dev/null; then
    echo "Успешно: $CERT_OUT создан."
else
    echo "Ошибка при экспорте сертификата (возможно, неверный пароль)."
    exit 1
fi

# Извлечение закрытого ключа (без шифрования)
echo "Экспорт закрытого ключа..."
if openssl pkcs12 -in "$PFX_FILE" -nocerts -out "$KEY_OUT" -nodes -password pass:"$PASSWORD" 2>/dev/null; then
    echo "Успешно: $KEY_OUT создан."
else
    echo "Ошибка при экспорте закрытого ключа."
    exit 1
fi

echo "Готово! Все файлы успешно созданы."
