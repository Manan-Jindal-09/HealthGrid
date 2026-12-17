"""Real-time synchronisation (Stage 5): WebSocket delivery of domain events.

Flow: business service commits -> ``publisher.publish`` -> Redis Pub/Sub ->
every worker's ``RedisSubscriber`` -> local ``ConnectionManager`` -> authorised
WebSocket clients. REST APIs stay the source of truth; events are hints to refresh.
"""
