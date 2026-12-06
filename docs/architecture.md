# Архитектура и проверка реализуемости

Проверено 2026-12-05 по официальным источникам TRON и публичным ответам Mainnet.

## Источники

- https://developers.tron.network/docs/multi-signature
- https://developers.tron.network/docs/transaction-signature-validation
- https://developers.tron.network/reference/account-getaccount
- https://developers.tron.network/reference/walletsolidity-getaccount
- https://developers.tron.network/reference/get-transaction-info-by-account-address
- https://developers.tron.network/reference/rate-limits
- https://developers.tron.network/reference/getblockbynum
- https://developers.tron.network/reference/getnowblock
- https://developers.tron.network/reference/gettransactionbyid
- https://developers.tron.network/reference/gettransactioninfobyid-1
- https://github.com/tronprotocol/protocol/blob/master/core/Tron.proto
- https://github.com/tronprotocol/protocol/blob/master/core/contract/account_contract.proto
- https://github.com/tronprotocol/java-tron/blob/develop/chainbase/src/main/java/org/tron/core/capsule/AccountCapsule.java

## План модулей

CLI (argparse/rich) → сервис анализа → чистые функции permissions/history/signatures/correlation.
Сервис использует TronGrid v1 для перечисления исходящих транзакций и отдельный
Solidity HTTP RPC для подтверждённых состояний, блоков, тел транзакций и receipts.
SQLite хранит факты, provenance, снимки, подписи, отношения, кеш и checkpoint.
Индексатор сканирует только явно заданный диапазон. Рекурсия — BFS с лимитами.

## Семантика и ограничения

1. Owner/Active/Witness извлекаются из solidified getaccount; пустой объект означает
   отсутствие аккаунта в этом состоянии, исключение API — недоступность данных.
   При отсутствии явного Owner узел использует ключ аккаунта с весом и порогом 1.
   Active учитывается только при наличии записи в состоянии аккаунта.
2. Operations — 32 байта, контракт n соответствует bit n%8 байта n//8.
   Неизвестные номера сохраняются. Witness не авторизует обычные транзакции.
3. История v1 имеет fingerprint, limit ≤ 200, only_confirmed и фиксированное окно.
   Данные критичных транзакций перепроверяются Solidity API. Исчерпание пагинации
   означает только исчерпание ответа провайдера, не доказательство полной истории.
4. Обновление заменяет всю конфигурацию; Active ID назначаются 2, 3, ... по порядку.
   Порядок транзакций определяется позицией в solidified блоке, не временем/txid.
   Receipt с отсутствующим result имеет protobuf-default success; явный FAILED,
   неуспешный receipt.result или contractRet исключают изменение.
5. Хеш подписи = SHA256(raw_data_hex), сверяется с txID. JSON не сериализуется
   вместо protobuf. secp256k1 recovery → Keccak256(pubkey без 04) → 41 + 20 байт.
   Восстановление ключа и историческая авторизация — отдельные статусы.
6. Первый предыдущий снимок UNKNOWN. Для авторизации старой транзакции требуется
   непрерывное покрытие блоков между известным update и исследуемой транзакцией;
   текущее состояние не применяется назад. Update подписывается старым состоянием.
7. Reverse search находит только ключи из наблюдаемых обновлений, включая позднее
   удалённые. Кандидаты перепроверяются свежим getaccount. Отсутствие совпадений
   в частичном индексе не доказывает отсутствие отношений во всей сети.
8. Индексатор атомарно сохраняет все обновления блока и отметку обработки.
   Пропущенные блоки остаются в учёте и повторяются при следующем запуске диапазона.
   Повторное сканирование идемпотентно. Никакого автоматического полного сканирования.
9. Общий ключ означает техническую связь. Вес, порог, временные границы и txid
   сохраняются в доказательстве; одновременность без установленного интервала UNKNOWN.

## Реальная проверка API до реализации

Проверены публичные ответы Solidity Mainnet для блока 88601762:
getaccount, тело транзакции и receipt. Проверены поля raw_data_hex,
signature, ret, owner_permission, active_permission, blockNumber, blockTimeStamp.
Первый запрос v1 получил rate limit без API-ключа. После паузы API вернул
страницу истории с `meta.fingerprint` и `blockNumber` в строках `data`.
Проверка через Python-клиент подтвердила переход на следующую страницу.

Проверено подтверждённое обновление из блока 79669857.
Solidity RPC вернул `contractRet=SUCCESS` и receipt без поля `result`.
Owner содержит два ключа с весами 1 и порогом 2.

Никаких приватных ключей, подписи/отправки транзакций, анализа переводов и балансов
в рабочем коде.
