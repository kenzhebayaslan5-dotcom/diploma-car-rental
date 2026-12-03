# AutoRent REST API

Аутентификация: `Authorization: Bearer <api_token>`. Демо-токен: `demo-token-manager`.

| Әдіс | Жол | Сипаттамасы |
|---|---|---|
| GET | `/api/v1/cars/available?start=2026-12-10T10:00&end=2026-12-13T10:00&class=econom` | Бос көліктер және баға есебі |
| POST | `/api/v1/bookings` | Брондау құру: `{"car_id":1,"customer_id":1,"start":"…","end":"…","extras":["gps"]}` (менеджер/әкімші) |
| GET | `/api/v1/bookings/<id>` | Брондау мәліметі және төлем балансы |
| GET | `/api/v1/stats` | Автопарк күйі, белсенді жалдау, ескертулер |

```bash
curl -H "Authorization: Bearer demo-token-manager" http://127.0.0.1:5000/api/v1/stats
```
