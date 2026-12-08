# Computer networks: quick revision notes

## The layered model

The OSI model is a conceptual framework that splits network communication into seven layers. The seven layers of the OSI model are physical, data link, network, transport, session, presentation and application. In practice the Internet uses the four-layer TCP/IP model, which merges the top three OSI layers into a single application layer.

A protocol is a set of rules that two machines follow to exchange messages. Encapsulation means that each layer wraps the data from the layer above with its own header.

## Transport layer

TCP is a connection-oriented protocol that guarantees reliable, in-order delivery of a byte stream. A TCP connection starts with a three-way handshake of SYN, SYN-ACK and ACK packets. UDP is a connectionless protocol that sends independent datagrams without delivery guarantees. Video calls and online games often prefer UDP because a late packet is worse than a lost one.

Flow control prevents a fast sender from overwhelming a slow receiver. Congestion control refers to the way TCP slows down when the network itself is overloaded, for example by halving its window after packet loss.

## Network layer

An IP address is a numeric label that identifies a device's interface on a network. An IPv4 address is 32 bits long, while an IPv6 address is 128 bits long. Routers forward packets between networks by looking up the destination address in a routing table. NAT stands for Network Address Translation, which lets many private devices share one public IPv4 address.

## Application layer

DNS is the system that translates human-readable domain names into IP addresses. HTTP is a stateless request-response protocol used by the web, and HTTPS is HTTP carried over TLS encryption. By default HTTP uses port 80 and HTTPS uses port 443.

## Performance

Latency is the time it takes for one bit to travel from sender to receiver. Bandwidth is the maximum rate at which data can be sent over a link, usually measured in bits per second. Throughput describes the rate of successful delivery actually achieved, which is often lower than the bandwidth.
