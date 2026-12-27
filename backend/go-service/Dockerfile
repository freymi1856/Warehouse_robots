FROM golang:1.25-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -trimpath -o /backend .

FROM alpine:3.22
COPY --from=build /backend /usr/local/bin/backend
USER 65534
ENTRYPOINT ["/usr/local/bin/backend"]
